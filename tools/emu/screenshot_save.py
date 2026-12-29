# SPDX-License-Identifier: GPL-3.0-or-later
r"""Check the screenshot save FUN_004f9fb0 (Src/D2WinMain.cpp) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python screenshot_save.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004f9fb0

FUN_004f9fb0 (`0x4f9fb0..0x4fa0ba`, 269 bytes, one stack word and `ret 4`;
EDI, EBX and ESI are its other inputs) picks a file name and hands a 0x4e40
byte record to three ijl11 imports:

    004f9fb3  MOV eax,0x4f40 / CALL 0x6831b0   ; the stack probe: EBP stays,
              ; ESP drops by 0x4f40, so the record lives at [EBP-0x4f40] and a
              ; name buffer of its own at [EBP-0x100], the two 0x4e40 apart
    004f9fc0  MOV eax,[0x72dc40] / PUSH eax / LEA ecx,[ebp-0x100] /
              PUSH 0x6dc6b8 / PUSH ecx / CALL 0x6823fd
              ; the C formatter (cdecl: buffer, format, value) with the string
              ; "Screenshot%03d.jpg" and DAT_0072dc40; ADD ESP,0xc after it
    004f9fd7  ADD dword [0x72dc40],1           ; the counter moves on for the
              ; next attempt, read again on each pass round the loop
    004f9fe1  TEST esi,esi / mov ecx,esi / jne +5 / lea ecx,[ebp-0x100]
              ; ESI when it is nonzero, otherwise the buffer just written
    004f9fef..004fa007  PUSH 0/PUSH 0x80/PUSH 3/PUSH 0/PUSH 0/MOV edx,0x80000000/
              CALL 0x406960 (CreateFileA: name in ECX, GENERIC_READ in EDX, then
              share 0, security 0, OPEN_EXISTING 3, FILE_ATTRIBUTE_NORMAL 0x80,
              template 0; ret 0x14) / CMP eax,-1 / JE the save path
    004fa009  MOV ecx,eax / CALL 0x4069a0      ; CloseHandle on that handle
    004fa010  TEST esi,esi / JE 0x4f9fc0       ; ESI == 0 tries the next name;
              ; otherwise the epilogue runs and the name was taken
    004fa01a..004fa037  PUSH 0x4e40/PUSH 0/PUSH [ebp-0x4f40]/CALL 0x681ef0
              ; memset(record, 0, 0x4e40), then CALL [0x6cc5e0] with the record
              ; pushed (ijl11 ordinal 2; its caller leaves ESP alone)
    004fa03d..004fa07f  the record's words: +4 the stack word, +8 EDI, +0xc EBX,
              ; +0x10 align4(3*EDI) - 3*EDI, +0x18 the constant 1, +0x20 ESI
              ; when nonzero otherwise the name buffer; +0x2c/+0x30 copies of
              ; EDI and EBX, +0x50 the quality 0x64
    004fa085..004fa0a4  PUSH 8/LEA ecx,[ebp-0x4f40]/PUSH ecx/.../CALL [0x6cc5e4]
              ; ordinal 5 with the record in ECX and on the stack, then the 8
    004fa0aa..004fa0b1  LEA edx,[ebp-0x4f40] / PUSH edx / CALL [0x6cc5e8]
              ; ordinal 3 on the record; then `ret 4`

The three imports are ijl11's: its descriptor holds those three ordinals (2, 5
and 3) and nothing else, and `apps/whisper/ijl11.def` forwards the same three.
Their names stay unknown, so this oracle reads them as ordinals; what it checks
is the name they are handed and the record's words.

Callers (`XrefsTo 0x4f9fb0` on 2026-12-23): FUN_004fa0c0 at 0x4fa12c and
FUN_004fa7a0 at 0x4fa808. Both throttle on `GetTickCount` (a second), ask
FUN_004f59b0 for two dimensions, allocate 3*w*h bytes from the debug allocator
with the file name ".\\Src\\D2WinMain.cpp" (0x6dc6a4), fill it with FUN_004f6250
and call this with EDI/EBX the two dimensions, that buffer as its stack word and
ESI 0 — so a ported caller supplies no name.

## The oracle

The frame is filled with a known pattern first, so a record that is not cleared
shows. DAT_0072dc40 and the format string are planted per run; the C formatter
FUN_006823fd, the file wrappers FUN_00406960/FUN_004069a0 and the three ijl11
slots get recorders, and a case says which names already exist: an open answers
a fake handle for one of them and -1 otherwise. The frame's two addresses come
out of Emu.call's stack arithmetic, so the model checks the pointers too. Then
the run is diffed against the model on its call log, its counter and the 0x4e40
bytes of the record (zeros outside the nine words above).

`--mutation-check` bends the model one defect at a time and requires each to
fail; the fixed cases go first so `--count 1` reaches them.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import unicorn.x86_const as uc

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4F9FB0
STOCK = bytes.fromhex("558becb8404f0000e8f39118008d4900")
assert len(STOCK) == 16, f"STOCK is {len(STOCK)} bytes"
COUNTER_G = 0x72DC40            # DAT_0072dc40, the screenshot counter
FORMAT_G = 0x6DC6B8             # "Screenshot%03d.jpg"
DEFAULT_FORMAT = b"Screenshot%03d.jpg"
FORMATTER = 0x6823FD            # FUN_006823fd: the C formatter, cdecl
OPEN_WRAPPER = 0x406960         # FUN_00406960: CreateFileA (name ECX, access EDX)
CLOSE_WRAPPER = 0x4069A0        # FUN_004069a0: CloseHandle (handle in ECX)
# (slot, name, stack words, ECX set by this code): the first and the last get
# their ECX from stale code, so only ordinal 5's is worth recording.
IJL_SLOTS = ((0x6CC5E0, "ijl_ord2", 1, False),
             (0x6CC5E4, "ijl_ord5", 2, True),
             (0x6CC5E8, "ijl_ord3", 1, False))
ACCESS = 0x80000000            # GENERIC_READ
SHARE, SECURITY, DISPOSITION, FLAGS, TEMPLATE = 0, 0, 3, 0x80, 0
QUALITY = 0x64                 # the record's +0x50
COUNT_WORD = 0x18              # the record's constant 1 at +0x18
STATE_SIZE = 0x4E40            # memset(record, 0, STATE_SIZE)
NAME_FRAME_OFFSET = -0x100     # the name buffer, EBP + NAME_FRAME_OFFSET
STATE_FRAME_OFFSET = -0x4F40   # the record, EBP + STATE_FRAME_OFFSET
FAKE_HANDLE = 0x0000BEEF       # what an open answers for a name that exists
CALL_LIMIT = 200_000
MAX_ATTEMPTS = 16              # a case whose names are taken forever stops here
EXPLICIT_NAME = b"Custom shot.jpg"


class CaseFailure(Exception):
    pass


def pattern(size, seed):
    """A block with no zero byte in it, so an uncleared word shows."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def frame_addresses(argument_count=1):
    """The name buffer and the record of one run: Emu.call lays its stack out
    from the top of emu.STACK, the function pushes EBP and moves ESP by
    STATE_SIZE through FUN_006831b0."""
    sp = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (argument_count + 1)
    ebp = sp - 4
    return ebp + NAME_FRAME_OFFSET, ebp + STATE_FRAME_OFFSET


def cformat(fmt, args):
    """The C formatter's decimal conversion with an optional zero-fill width.
    Anything else raises, so a planted format string cannot slip by."""
    out, index, position = "", 0, 0
    while position < len(fmt):
        char = fmt[position]
        if char != "%":
            out, position = out + char, position + 1
            continue
        spot, digits = position + 1, ""
        while spot < len(fmt) and fmt[spot].isdigit():
            digits += fmt[spot]
            spot += 1
        if fmt[spot] != "d":
            raise ValueError(f"the formatter cannot take %{fmt[position + 1:]}")
        value = args[index]
        index += 1
        out += "%0*d" % (int(digits) if digits else 0, value)
        position = spot + 1
    return out


class World:
    """One emulator's hooks: the formatter, the two file wrappers and the
    three ijl11 slots, recorded in order."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.taken = frozenset()
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} "
                             f"head bytes the oracle reads")
        machine.hook(FORMATTER, self._format, 0)
        machine.hook(OPEN_WRAPPER, self._open, 5)
        machine.hook(CLOSE_WRAPPER, self._close, 0)
        for slot, name, nstack, with_ecx in IJL_SLOTS:
            address = machine.r32(slot)
            machine.slots[address] = (name, self._ijl(name, nstack, with_ecx))

    def _ijl(self, name, nstack, with_ecx):
        """A recorder for one import call: its stack words, and ECX when this
        code puts the record there."""
        def run(event):
            words = tuple(event.arg(index) for index in range(nstack))
            if with_ecx:
                return self.log.append((name,) + words + (event.mu.reg_read(uc.UC_X86_REG_ECX,),)) \
                    or 0x1234, nstack
            self.log.append((name,) + words)
            return 0x1234, nstack
        return run

    def _format(self, event):
        """FUN_006823fd (cdecl: buffer, format, value): the text it writes."""
        dest = event.arg(0)
        fmt = event.cstr(event.arg(1))
        text = cformat(fmt, [event.arg(index) for index in range(2, 5)])
        event.mu.mem_write(dest, text.encode("latin-1") + b"\0")
        self.log.append(("format", dest, fmt, event.arg(2), text))
        return len(text)

    def _open(self, event):
        """FUN_00406960: the name in ECX, the access word and its five stack
        words; a name that exists answers a handle, another -1."""
        ecx = event.mu.reg_read(uc.UC_X86_REG_ECX)
        edx = event.mu.reg_read(uc.UC_X86_REG_EDX)
        name = event.cstr(ecx)
        self.log.append(("open", ecx, name, edx)
                        + tuple(event.arg(index) for index in range(5)))
        return FAKE_HANDLE if name in self.taken else -1

    def _close(self, event):
        """FUN_004069a0: the handle it closes."""
        self.log.append(("close", event.mu.reg_read(uc.UC_X86_REG_ECX)))
        return 0


def model(case, claim=None):
    """Replay the probe loop and the record's words with one defect planted.
    Returns (log, counter, words, clear_end): on the save path `words` are the
    record's non-zero dwords and `clear_end` the offset past which the pattern
    survives; when a name was taken and nothing is saved `words` is None and
    the record still holds its pattern."""
    name_buffer, state = frame_addresses()
    fmt = case["format"].decode("latin-1")
    counter = case["counter"]
    log, attempts = [], 0
    while True:
        value = counter
        if claim == "counter_cached":
            value = case["counter"]
        elif claim == "counter_starts_zero":
            value = attempts
        if claim == "format_width_dropped":
            text = f"Screenshot{value}.jpg"
        elif claim == "format_string_ignored":
            text = "Screenshot%03d.jpg" % value
        else:
            text = cformat(fmt, [value])
        log.append(("format", name_buffer, fmt, value, text))
        explicit = bool(case["esi"]) and claim != "explicit_name_ignored"
        target = case["esi"] if explicit else name_buffer
        probed = EXPLICIT_NAME.decode("latin-1") if explicit else text
        taken_names = frozenset() if claim == "taken_ignored" else case["taken_set"]
        exists = probed in taken_names or claim == "exists_always"
        log.append(("open", target, probed, ACCESS, SHARE, SECURITY, DISPOSITION,
                    FLAGS, TEMPLATE))
        attempts += 1
        if claim != "counter_not_incremented":
            counter = (counter + 1) & 0xFFFFFFFF
        if exists:
            handle = FAKE_HANDLE ^ 1 if claim == "close_handle_wrong" else FAKE_HANDLE
            log.append(("close", handle))
            if case["esi"] or claim == "probe_loop_once" or attempts >= MAX_ATTEMPTS:
                break                       # its name is taken, or the loop stops
        else:
            break                           # a free name: the record follows
    if not exists:
        words = record_words(case, name_buffer, state, claim)
        log.append(("ijl_ord2", state))
        log.append(("ijl_ord5", state, 8, state))
        log.append(("ijl_ord3", state))
        clear_end = 0x100 if claim == "zero_run_short" else STATE_SIZE
    else:
        words, clear_end = None, 0
    return log, counter, words, clear_end


def record_words(case, name_buffer, state, claim):
    """The record's non-zero dwords after the three imports."""
    width, height = case["edi"], case["ebx"]
    if claim == "padding_ignored":
        padding = 0
    elif claim == "padding_from_width":
        padding = ((width + 3) & ~3) - width
    else:
        padding = ((3 * width + 3) & ~3) - 3 * width
    if claim == "dimensions_swapped":
        width, height = height, width
    words = {0x08: width & 0xFFFFFFFF, 0x0C: height & 0xFFFFFFFF, 0x10: padding & 0xFFFFFFFF}
    if claim != "argument_field_missing":
        words[0x04] = case["data"] & 0xFFFFFFFF
    if claim != "planes_word_missing":
        words[COUNT_WORD] = 1
    name_field = case["esi"] if case["esi"] and claim != "data_field_is_buffer" \
        else name_buffer
    words[0x20] = name_field & 0xFFFFFFFF
    if claim != "dimension_copies_missing":
        words[0x2C] = width & 0xFFFFFFFF
        words[0x30] = height & 0xFFFFFFFF
    words[0x50] = {"quality_missing": 0, "quality_value_wrong": 8}.get(claim, QUALITY)
    return words


def prepare(machine, world, case):
    """Plant the counter and the format string, resolve an explicit name and
    fill the frame with its pattern."""
    case["esi"] = machine.put(EXPLICIT_NAME) if case["explicit"] else 0
    case["taken_set"] = frozenset(case["taken"])
    world.taken = case["taken_set"]
    world.log.clear()
    name_buffer, state = frame_addresses()
    machine.w32(COUNTER_G, case["counter"] & 0xFFFFFFFF)
    machine.mu.mem_write(FORMAT_G, case["format"] + b"\0")
    machine.mu.mem_write(state - 16, pattern(STATE_SIZE + 0x210, case["seed"] & 0x7F))
    return case


def verify(machine, world, case, claim=None):
    """Run the function and diff it, its counter and the record against the
    model."""
    prepare(machine, world, case)
    name_buffer, state = frame_addresses()
    machine.call(FUNC, case["data"],
                 regs={"EDI": case["edi"], "EBX": case["ebx"], "ESI": case["esi"]},
                 limit=CALL_LIMIT)
    want_log, counter, words, clear_end = model(case, claim)
    if world.log != want_log:
        raise CaseFailure(f"call log: got {world.log} want {want_log}")
    got_counter = machine.r32(COUNTER_G)
    if got_counter != counter:
        raise CaseFailure(f"DAT_0072dc40: got {got_counter:#x} want {counter:#x}")
    record = bytes(machine.read(state, STATE_SIZE))
    pattern_bytes = pattern(STATE_SIZE + 0x210, case["seed"] & 0x7F)
    if len(record) < STATE_SIZE or len(pattern_bytes) < STATE_SIZE + 0x210:
        raise CaseFailure("the frame's bytes came up short")
    for offset in range(0, STATE_SIZE - 3, 4):
        value = int.from_bytes(record[offset:offset + 4], "little")
        if words is not None and offset < clear_end:
            expected = words.get(offset, 0)
        else:
            expected = int.from_bytes(pattern_bytes[offset + 16:offset + 20], "little")
        if value != expected & 0xFFFFFFFF:
            raise CaseFailure(f"record +{offset:#x}: got {value:#x} want {expected:#x}")
    return case


def run_case(machine, world, case, claim=None):
    try:
        verify(machine, world, case, claim=claim)
    except CaseFailure as err:
        raise SystemExit(f"case failed: {err}") from None


def make(seed, **overrides):
    """A case: a counter, two dimensions, the stack word and the names that
    already exist."""
    rng = random.Random(seed)
    case = {"seed": seed,
            "counter": rng.choice((0, 1, 7, 42, 99, 100, 997, 1_000, 12_345)),
            "format": DEFAULT_FORMAT,
            "edi": rng.choice((640, 641, 799, 800, 1_024, 1_920)),
            "ebx": rng.choice((480, 481, 600, 768, 1_080)),
            "explicit": seed % 7 == 3,
            "data": emu.HEAP + 0x1000 * (seed % 97),
            "taken": ()}
    case.update(overrides)
    return case


FIXED = (
    ("counter_starts_high", {"counter": 997}),
    ("first_name_taken", {"counter": 4, "taken": ("Screenshot004.jpg",)}),
    ("two_names_taken", {"counter": 1, "taken": ("Screenshot001.jpg", "Screenshot002.jpg")}),
    ("explicit_name_free", {"explicit": True, "counter": 6}),
    ("explicit_name_taken", {"explicit": True, "counter": 6,
                             "taken": ("Custom shot.jpg",)}),
    ("odd_width", {"counter": 8, "edi": 641, "ebx": 481}),
    ("even_width", {"counter": 9, "edi": 640, "ebx": 480}),
    ("planted_format", {"counter": 5, "format": b"Shot%d.bmp"}),
    ("wide_counter", {"counter": 100_000}),
    ("big_dimensions", {"counter": 3, "edi": 1_920, "ebx": 1_080, "data": 0x12345678}),
)

CLAIMS = ("counter_cached", "counter_not_incremented", "counter_starts_zero",
          "format_string_ignored", "format_width_dropped", "probe_loop_once",
          "taken_ignored", "exists_always", "close_handle_wrong",
          "explicit_name_ignored", "data_field_is_buffer", "argument_field_missing",
          "dimensions_swapped", "dimension_copies_missing", "planes_word_missing",
          "padding_ignored", "padding_from_width", "quality_missing",
          "quality_value_wrong", "zero_run_short")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261223)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    world = World(machine)

    fixed = []
    for index, (_, overrides) in enumerate(FIXED):
        case = make(500_940 + index * 71, **overrides)
        run_case(machine, world, case)
        fixed.append(case)
    made = len(fixed)

    seed = args.seed
    while made < args.count:
        case = make(seed + made)
        try:
            verify(machine, world, case)
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} screenshot_save")

    if args.mutation_check:
        for claim in CLAIMS:
            caught, probe = False, 0
            while not caught and probe < 60:      # fixed cases first, then random probes
                if probe < len(FIXED):
                    case, label = fixed[probe], f"fixed {FIXED[probe][0]}"
                else:
                    case, label = make(seed + 9_000 + probe), f"seed {seed + 9_000 + probe}"
                try:
                    verify(machine, world, case)
                except CaseFailure as err:
                    raise SystemExit(f"baseline probe failed ({label}): {err}") from None
                try:
                    verify(machine, world, case, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()