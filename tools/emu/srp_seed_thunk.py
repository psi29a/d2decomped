# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00528620 (srp_seed_thunk) of game.exe 1.14d against a model
transcribed from its disassembly and the call site.

Run: cd tools/emu && .venv/bin/python srp_seed_thunk.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00528620

`FUN_00528620` is eleven bytes at 0x528620..0x52862a (`Disasm 0x528620 0x52862f`,
2026-12-22), `55 8b ec 8b 09 5d e9 a5 f7 ff ff`:

    00528620  push ebp                   ; the caller's frame pointer goes down ...
    00528621  mov ebp,esp                ; ... and becomes the frame base for one word
    00528623  mov ecx,[ecx]              ; the context's first word replaces the context
    00528625  pop ebp                    ; the caller's frame pointer comes back untouched
    00528626  jmp 0x00527dd0             ; the rest runs as one tail call, stack and all

One site calls it — srp_context_init (FUN_00521b50) hands the static context at 0x88273c in
ECX with a GetTickCount word pushed above the return address, and the target reads that word
from [EBP+8]. So this oracle hands the thunk a context whose first word is an object pointer,
puts a value in each register and one stack word under the call, replaces the tail-call landing
at 0x527dd0 with a handler that reports what it saw, and checks nothing moved."""

import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP

import emu

FUNC = 0x528620                           # push ebp; mov ebp,esp; mov ecx,[ecx]; pop ebp; jmp
TARGET = 0x527DD0                         # the tail-call landing the wrapper jumps to
NAME = "srp_seed_thunk"

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

STOCK = bytes.fromhex("558bec8b095de9a5f7ffff")   # the eleven bytes above
TARGET_REL32 = TARGET - (FUNC + 11)         # the jmp operand's own arithmetic

CTX_DWORDS = 4                               # a context block: three words of its own, then the pointer
OBJ_DWORDS = 12                              # the object the context points at
BUFFER_DWORDS = 12                           # a caller buffer half the cases hand over as the stack word

LIMIT = 200_000

SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8          # the return word plus one stack word, as the call site leaves it
ESP_AFTER_RET = ENTRY_ESP + 4    # the hooked landing's ret pops the return word

PASS_THROUGH = ("EAX", "EBX", "ECX", "EDX", "ESI", "EDI", "EBP")   # what the landing sees
PRESERVED = ("EBX", "ECX", "EDX", "ESI", "EDI", "EBP")            # what it must hand back


def pattern(seed, length):
    """A block with no zero byte in it, so a stored zero shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(length))


CTX_HEAD = pattern(0xC0, 4 * (CTX_DWORDS - 1))     # the words before the context's pointer
OBJ_BODY = pattern(0x11, 4 * OBJ_DWORDS)           # the object's own contents
BUF_BODY = pattern(0x22, 4 * BUFFER_DWORDS)        # the buffer half the cases use
BELOW_BODY = pattern(0x33, 16)                     # a canary under the entry ESP


def word(value):
    return struct.pack("<I", value & 0xFFFFFFFF)


def ctx_image(obj):
    return word(obj) + CTX_HEAD            # the object pointer is the context's first word


class Rig:
    """One emulator: the tail-call landing at TARGET is replaced by a handler that reports what
    the real target would have been handed and answers with a value of its own; the context,
    object and buffer blocks are rewritten per case from the same contents the model gets."""

    def __init__(self, exe):
        machine = self.machine = emu.Emu(str(exe))
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        rel = int.from_bytes(machine.read(FUNC + 7, 4), "little", signed=True)
        if rel != TARGET_REL32:
            raise SystemExit(f"the jmp at {FUNC + 6:08x} names "
                             f"{machine.r32(FUNC + 7):08x}, not {TARGET:08x}")
        self.events = ()
        self.answer = 0
        self.arg_word = 0
        self.ctx = machine.alloc(4 * CTX_DWORDS)
        self.obj = machine.alloc(4 * OBJ_DWORDS)
        self.buffer = machine.alloc(4 * BUFFER_DWORDS)
        machine.hook(TARGET, self.on_landing, 0)

    def on_landing(self, machine):
        """What the landing saw: ESP exactly where the call left it with the return word and the
        caller's stack word above it, ECX replaced by the context's first word and every other
        register as it arrived; then an answer of our own, the tail call cleaning nothing."""
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        registers = tuple(machine.mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name))
                          for name in PASS_THROUGH)
        self.events = ((esp - ENTRY_ESP, machine.r32(esp), machine.r32(esp + 4), registers),)
        return self.answer

    def run(self, preset, answer):
        """Rewrite the three blocks from the fixed contents, call the thunk with one value in each
        register and one stack word, then read back what it left."""
        machine = self.machine
        self.answer, self.events = answer, ()
        holds = preset["with_buffer"]
        ctx_bytes = ctx_image(self.obj)
        machine.mu.mem_write(self.ctx, ctx_bytes)
        machine.mu.mem_write(self.obj, OBJ_BODY)
        machine.mu.mem_write(self.buffer, BUF_BODY)
        below_at = ENTRY_ESP - 16
        machine.mu.mem_write(below_at, BELOW_BODY)
        regs = {"EAX": preset["eax"], "EBX": preset["ebx"], "EDX": preset["edx"],
                "ESI": preset["esi"], "EDI": preset["edi"], "EBP": preset["ebp"]}
        self.arg_word = self.buffer if holds else preset["tick"]
        result = machine.call(FUNC, self.arg_word, ecx=self.ctx, edx=preset["edx"],
                              regs=regs, limit=LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("the tail call did not unwind to a real return")
        return {
            "target": self.events,
            "eax": result & 0xFFFFFFFF,
            "registers": [machine.mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name))
                          for name in PRESERVED],
            "frame": bytes(machine.read(ENTRY_ESP, 8)),
            "below": bytes(machine.read(below_at, 16)),
            "context": bytes(machine.read(self.ctx, len(ctx_bytes))),
            "object": bytes(machine.read(self.obj, len(OBJ_BODY))),
            "buffer": bytes(machine.read(self.buffer, len(BUF_BODY))),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
        }


def fixed_presets():
    """Three caller-shaped presets: its site hands the static context in ECX and a GetTickCount
    word on the stack, so one case lets a real buffer address ride as that stack word while
    another keeps a nonzero EBP."""
    return [
        {"eax": 0x2A, "ebx": 0, "edx": 0, "esi": 0, "edi": 0, "ebp": 0, "tick": 0x1A4F3C21,
         "with_buffer": False},
        {"eax": 0xFFFFFFFF, "ebx": 0xDEADBEEF, "edx": 0x9ABCDEF0, "esi": 0x00528620,
         "edi": 0x0BADC0DE, "ebp": 0, "tick": 0x004013C0, "with_buffer": True},
        # an EBP the thunk must hand back untouched, with a buffer in its place
        {"eax": 1, "ebx": 2, "edx": 4, "esi": 5, "edi": 6, "ebp": 0x7FFEFEFF,
         "tick": 0xFEE1DEAD, "with_buffer": True},
    ]


def random_presets(rng):
    return [{"eax": rng.getrandbits(32),
             "ebx": rng.choice((0, 1)) if rng.randrange(3) == 0 else rng.getrandbits(32),
             "edx": rng.getrandbits(32), "esi": rng.getrandbits(32), "edi": rng.getrandbits(32),
             "ebp": rng.choice([0x7FFE1234, rng.getrandbits(32)]),
             "tick": rng.getrandbits(32) | 1,
             "with_buffer": bool(rng.randrange(2))} for _ in range(6)]


def model(preset, answer, arg_word, ctx, obj, mutation=None):
    """What the thunk should do from its eleven bytes and the case inputs only: the context's
    first word replaces ECX at the landing, every other register rides untouched, and the stack
    keeps exactly what the caller left there."""
    passed = dict(preset)
    registers_at_landing = (passed["eax"], passed["ebx"], obj, passed["edx"],
                            passed["esi"], passed["edi"], passed["ebp"])
    target = ((0, emu.RET_MAGIC & 0xFFFFFFFF, arg_word, registers_at_landing),)

    if mutation == "landing_not_taken":            # as if the jmp fell through into nothing
        target = ()
    elif mutation == "deref_skipped":              # as if ECX had kept pointing at the context
        registers_at_landing = (passed["eax"], passed["ebx"], ctx,
                                passed["edx"], passed["esi"], passed["edi"], passed["ebp"])
        target = ((0, emu.RET_MAGIC & 0xFFFFFFFF, arg_word, registers_at_landing),)
    elif mutation == "deref_double":               # as if it followed the pointer one more time
        first = OBJ_BODY[:4]                        # the object's own first word, if it has one
        obj2 = int.from_bytes(first, "little") if len(first) == 4 else 0
        registers_at_landing = (passed["eax"], passed["ebx"], obj2,
                                passed["edx"], passed["esi"], passed["edi"], passed["ebp"])
        target = ((0, emu.RET_MAGIC & 0xFFFFFFFF, arg_word, registers_at_landing),)
    elif mutation == "eax_cleared_at_landing":
        registers_at_landing = (0,) + registers_at_landing[1:]
        target = ((0, emu.RET_MAGIC & 0xFFFFFFFF, arg_word, registers_at_landing),)
    elif mutation == "a_word_popped_first":        # as if the push had not been balanced
        target = ((-4, emu.RET_MAGIC & 0xFFFFFFFF, arg_word, registers_at_landing),)

    eax = answer
    if mutation == "answer_lost":                  # as if it answered zero instead
        eax = 0
    elif mutation == "answer_is_the_callers_eax":  # as if it kept what arrived in EAX
        eax = preset["eax"]

    after = [passed["ebx"], obj, passed["edx"], passed["esi"], passed["edi"], passed["ebp"]]
    if mutation == "registers_dropped":            # as if the landing cleared them on its way out
        after = [0] * len(after)
    elif mutation == "ebp_reset":                  # as if EBP came back at zero
        after = [value if name != "EBP" else 0 for name, value in zip(PRESERVED, after)]

    frame = word(emu.RET_MAGIC) + word(arg_word)

    below = bytearray(BELOW_BODY)
    below[12:16] = word(passed["ebp"])             # the push leaves the caller's EBP behind
    if mutation == "below_written":                # as if it stored one more word under the entry
        below[4:8] = b"\0\0\0\0"

    context = ctx_image(obj)
    if mutation == "context_written":              # as if it stored one more word into the block
        context = bytearray(context)
        context[8:12] = b"\0\0\0\0"                # over the pointer itself
    object_image = OBJ_BODY
    if mutation == "object_written":               # as if the target had filled the object
        object_image = bytearray(object_image)
        object_image[8:12] = b"\0\0\0\0"
    buffer_image = BUF_BODY
    if mutation == "buffer_written" and preset["with_buffer"]:   # as if it filled the buffer
        buffer_image = bytearray(buffer_image)
        buffer_image[0] = 0

    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":              # as if it cleaned an extra word
        esp += 4
    elif mutation == "esp_not_restored":           # as if the tail call never unwound
        esp -= 4

    return {
        "target": target,
        "eax": eax & 0xFFFFFFFF,
        "registers": after,
        "frame": bytes(frame),
        "below": bytes(below),
        "context": bytes(context),
        "object": object_image if isinstance(object_image, bytearray) else bytes(object_image),
        "buffer": buffer_image if isinstance(buffer_image, bytearray) else bytes(buffer_image),
        "esp": esp,
    }


OBSERVABLES = ("target", "eax", "registers", "frame", "below", "context", "object", "buffer", "esp")

MUTATIONS = ("landing_not_taken", "deref_skipped", "deref_double", "eax_cleared_at_landing",
             "a_word_popped_first", "answer_lost", "answer_is_the_callers_eax",
             "registers_dropped", "ebp_reset", "below_written",
             "context_written", "object_written", "buffer_written", "esp_off_by_four",
             "esp_not_restored")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if isinstance(got, tuple) and isinstance(want, tuple):
        for index, (a, b) in enumerate(zip(got, want)):
            if a != b:
                return describe(key + f"[{index}]", a, b)
        return f"{key} length got={len(got)} want={len(want)}"
    if isinstance(got, list) and isinstance(want, list):
        for index, (a, b) in enumerate(zip(got, want)):
            if a != b:
                return f"{key}[{index}] got=0x{a & 0xFFFFFFFF:08x} want=0x{b & 0xFFFFFFFF:08x}" \
                    if isinstance(a, int) else f"{key}[{index}] got={a!r} want={b!r}"
        return None
    if isinstance(got, bytes) and isinstance(want, bytes):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"{key} first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x}")
        return f"{key} length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the fixed presets then random ones and compare against the model."""
    rng = random.Random(seed)
    rig = Rig(exe)
    presets = fixed_presets()
    while len(presets) < max(count, 6):
        presets.extend(random_presets(rng))
    presets = presets[:max(count, 6)]
    for case_index, preset in enumerate(presets):
        answer = 0x1FACE000 + case_index * 0x10007          # never equal to a preset value
        got = rig.run(preset, answer)
        want = model(preset, answer, rig.arg_word, rig.ctx, rig.obj, mutation)
        for key in OBSERVABLES:
            if got[key] == want[key]:
                continue
            difference = describe(key, got[key], want[key])
            if difference is not None:
                return (f"case {case_index} FUN_{FUNC:08x} buffer={preset['with_buffer']} "
                        f"{key}: {difference}")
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
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = 3
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, 6)} cases for FUN_{FUNC:08x} {NAME} "
          f"({fixed} of them fixed); the tail call lands at {TARGET:08x}", flush=True)
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}", flush=True)


if __name__ == "__main__":
    main()