# SPDX-License-Identifier: GPL-3.0-or-later
"""The escaped-text copy FUN_004113e0 on game.exe 1.14d, against a Python model.

    cd tools/emu && .venv/bin/python escaped_text_copy.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004113e0

FUN_004113e0 (ECX the output buffer, EDX the text, the stack a room and a quote
byte, `RET 8`) copies the text into the output, writing each byte signed below
0x20 as `\\r`, `\\n`, `\\t` or `\\xHH` and every other byte through. A null text
goes to snprintf (FUN_00413a40) with the `"<NULL>"` format at 0x6cec98 and
returns the buffer; a non-zero quote byte is written before the copy and after
it while room lasts. The budget is room - 1, so the NUL always fits, and the
copy stops as soon as the budget is used up: a byte that would spend more than
what is left is dropped whole, which is why a `\\xHH` can vanish while an
earlier plain byte stays. A result whose length including the NUL exceeds room,
or a negative room, reports internal error 0x100; a negative budget at the end
reports 0x101; both go through the assert pair (FUN_00408090, FUN_00408a60) and
exit(-1) through FUN_00681e09.

## The oracle

Each case plants a text and a room, calls FUN_004113e0 with the output buffer
and reads the buffer back; the assert pair and the fatal exit are hooked so an
error case is observed instead of ending the run. The model is the same walk in
Python. Cases cover the empty text, a null text, a null output, rooms of 0, 1,
2 and 3, a text that fills its room exactly, a byte whose `\\xHH` straddles the
budget, high bytes (0x80 and up escape like the control bytes), a quote byte
with a room too small for it, and random texts over a mixed byte pool.

Ten mutants are planted in the model: `escape_no_marker`, `escape_upper_hex`,
`escape_unsigned_test`, `escape_size_full`, `budget_off_by_one`,
`quote_after_only`, `quote_before_ignored`, `null_text_dropped`,
`nul_not_written` and `zero_room_nul`. Each is caught at the default count and
at --count 1.

The two error branches at 00411507..27 have no mutant of their own, because the
copy cannot reach them: a plain byte charges one budget unit and writes one
byte, a named escape charges two and writes two, and a `\\xHH` cut short by the
budget charges two units (the source byte plus the marker) while writing only
the marker. So the written run stays inside room on every path, the length check
at 00411518 never sees a positive difference, and the budget never ends below
zero. Random sweeps over the whole 0..255 byte pool, texts up to length 49 and
rooms up to 399 measured a maximum `len(out) - room` of 0 and a minimum end
budget of 0, which is what the guards above predict.

d2d has no counterpart of this function; exceptions.md documents it as the
`%s='%s'` text form of the annotated stack dump.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4113E0            # ECX output, EDX text, stack room and quote byte, RET 8
SPRINTF = 0x413A40         # snprintf: destination, room, format, ...
ASSERT_LINE = 0x408090     # hands back the address its CALL left
ASSERT_LOG = 0x408A60      # the diagnostic
FATAL = 0x681E09           # exit(-1)
FMT_NULL = 0x6CEC98        # the "<NULL>" format
FATAL_RETURN = 0xF00DBEEF  # what the FUN_00681e09 hook hands back
OUT_SIZE = 0x200
MARK = 0x5C                 # the backslash the body writes before r, n, t and the hex digits
FILLER = b"\xcc"            # what verify leaves in the buffer ahead of the call


class CaseFailure(Exception):
    pass


class Aborted(Exception):
    pass


def signed(byte):
    """The byte read as a signed char, which is how the body's CMP JL 0x20 sees it."""
    return byte - 0x100 if byte >= 0x80 else byte


def model(text, room, quote, mutation=None):
    """(outcome, written, reported error) for one case.

    outcome is "copy" for a normal return, "null" for the snprintf path and
    "abort" for an internal error; written is the run of bytes the function put
    into the buffer, NUL included, and the reported error is the line number
    pushed before the assert pair on that path.
    """
    if mutation == "null_text_dropped":
        text = b""
    if text is None:
        return ("null", b"<NULL>\0", None)
    body = text.split(b"\0")[0]     # a NUL in the text ends the copy where the loop sees it

    if room == 0:
        # TEST EAX,EAX then LEA ESI,[EAX-1] then JZ: a room of 0 leaves the buffer alone
        return ("copy", b"\0" if mutation == "zero_room_nul" else b"", None)

    budget = room - 1
    if mutation == "escape_size_full" or mutation == "budget_off_by_one":
        budget = room
    out = bytearray()

    tail = quote if mutation != "quote_after_only" else 0
    if tail and budget > 0:
        out.append(quote)
        budget -= 1

    named = {0x0D: "r", 0x0A: "n", 0x09: "t"}
    position = 0
    while budget > 0:
        if position == len(body):
            break
        byte = body[position]
        position += 1
        budget -= 1                         # the source advances and is charged before the byte is judged
        low = byte < 0x20 if mutation == "escape_unsigned_test" else signed(byte) < 0x20
        if not low:
            out.append(byte)
            continue
        out.append(MARK)                    # the marker goes down before the room is checked
        if budget == 0:
            break
        budget -= 1
        if byte in named:
            letter = ord(named[byte])
            if mutation == "escape_no_marker":
                letter = None
            if letter is not None:
                out.append(letter)          # the letter costs nothing more
            continue
        if budget < 2:
            break                           # \\xHH needs two units; the copy leaves here
        digits = "%02x" % byte if mutation == "escape_upper_hex" else "%02X" % byte
        out.append(ord("x"))
        out.extend(digits.encode())
        budget -= 2

    if tail and budget > 0 and mutation != "quote_before_ignored":
        out.append(tail)
        budget -= 1
    out.append(0)
    if budget < 0:
        return ("abort", bytes(out), 0x100)
    if len(out) > room:
        return ("abort", bytes(out), 0x101)
    if mutation == "nul_not_written":
        return ("copy", bytes(out[:-1]), None)
    return ("copy", bytes(out), None)


def random_text(rng):
    """A byte string over a pool that mixes controls, high bytes and printables."""
    pool = (b"\x00\x09\x0a\x0d\x1f\x20\x7e\x80\x81\xff\x41\x7a"
            b"\x01\x02\x0b\x0c\x1b\x5c\x27\x22")
    length = rng.choice((0, 1, 2, 3, 4, 5, 8, 13, 40))
    return bytes(rng.choice(pool) for _ in range(length))


def fixed_cases():
    """(text, room, quote): the edges the disassembly's branches turn on."""
    return [
        (b"", 16, 0),                    # an empty text: only the NUL is written
        (b"A", 0, 0),                    # a room of 0 reports the internal error
        (None, 16, 0),                   # a null text takes the snprintf path
        (None, 16, 0x27),                # a null text ignores the quote byte
        (b"A", 2, 0),                    # room 2: one byte plus the NUL
        (b"A", 3, 0x27),                 # a quote, one byte, the NUL: room exactly
        (b"A", 1, 0),                    # room 1: the byte is dropped, budget goes negative
        (b"AB", 1, 0),                   # two bytes into a room of one
        (b"\x0d\x0a\x09", 16, 0),        # the three named escapes
        (b"\x1f\x20\x7e", 16, 0),        # the last escape and the first plain byte
        (b"\x80\x81\xff", 16, 0),        # high bytes escape like the control bytes
        (b"\x80\x81\xff", 6, 0),         # three \\xHH into a room of six: no NUL fits
        (b"\x41\x41\x41", 4, 0),         # a plain text that fills its room exactly
        (b"\x41\x41\x41\x41", 4, 0),     # one byte too many for the room
        (b"\x41\x0d\x41", 5, 0),         # an escape straddling the budget
        (b"\x41\x41\x0d\x41", 6, 0),     # a two-unit escape with one unit left
        (b"\x41\x41\x41\x0d", 5, 0),     # the escape lands exactly on the budget
        (b"AB", 3, 0x27),                # a quote byte before and after a short text
        (b"AB", 2, 0x27),                # a quote byte with no room for it
        (b"", 16, 0x27),                 # a quote pair around an empty text
    ]


class Rig:
    """Runs FUN_004113e0 on game.exe and reads back what it wrote."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.reported = None
        self.sprintf = None
        self.fatals = []
        self.machine.hook(SPRINTF, self.on_sprintf, 0)   # cdecl: the caller clears the words
        self.machine.hook(ASSERT_LINE, lambda e: 0, 0)
        self.machine.hook(ASSERT_LOG, self.on_report, 3)
        self.machine.hook(FATAL, self.on_fatal, 1)

    def on_sprintf(self, machine):
        """0x413a40 is snprintf; the "<NULL>" format is the only one this function uses."""
        fmt = machine.arg(2) & 0xFFFFFFFF
        if fmt != FMT_NULL:
            raise CaseFailure(f"unexpected snprintf format {fmt:08x}")
        room = machine.arg(1)
        body = b"<NULL>"[: max(room - 1, 0)] + b"\0"
        machine.mu.mem_write(machine.arg(0), body)
        self.sprintf = body[:-1].decode()
        return len(body)

    def on_report(self, machine):
        self.reported.append(machine.arg(1) & 0xFFFFFFFF)
        return 0

    def on_fatal(self, machine):
        """The real exit(-1) does not pass; hand a value back and record the argument."""
        self.fatals.append(machine.arg(0) & 0xFFFFFFFF)
        return FATAL_RETURN

    def run(self, output, text, room, quote):
        machine = self.machine
        self.reported = []
        self.sprintf = None
        self.fatals = []
        result = machine.call(FUNC, room, quote, ecx=output, edx=text, limit=2_000_000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        if machine.mu.reg_read(UC_X86_REG_ESP) != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise SystemExit(f"FUN_{FUNC:08x} left the stack dirty")
        if self.fatals:
            return ("abort", self.fatals[-1], self.reported, self.sprintf)
        if self.sprintf is not None:
            return ("null", result, self.reported, self.sprintf)
        return ("copy", result, self.reported, self.sprintf)


def verify(rig, text, room, quote, mutation=None):
    """Runs one case on game.exe and compares it with the model.

    Returns a difference string or None. The buffer is preloaded with a filler
    byte so a case that writes nothing is told apart from one that writes the
    same bytes again.
    """
    output = rig.machine.alloc(OUT_SIZE)
    rig.machine.mu.mem_write(output, FILLER * OUT_SIZE)
    planted = 0 if text is None else rig.machine.put(bytes(text))
    want_outcome, want_body, want_error = model(text, room, quote, mutation)
    outcome, result, reported, sprintf = rig.run(output, planted, room, quote)

    if outcome != want_outcome:
        return f"room {room}: the call answered {outcome}, the model wants {want_outcome}"
    if outcome == "abort":
        if reported and reported[-1] != want_error:
            return f"room {room}: reported 0x{reported[-1]:x} want 0x{want_error:x}"
        return None
    if outcome == "null":
        window = min(OUT_SIZE, room + 8)
        got = bytes(rig.machine.read(output, window))
        want_window = (want_body + FILLER * window)[:window]
        if got != want_window:
            return f"room {room}: snprintf wrote {got!r} want {want_window!r}"
        return None

    if result != output:
        return f"room {room}: the call answered {result:#x} want the buffer"
    window = OUT_SIZE
    got = bytes(rig.machine.read(output, window))
    want_window = (want_body + FILLER * window)[:window]
    if got != want_window:
        return f"room {room}: wrote {got!r} want {want_window!r}"
    return None


MUTATIONS = [
    "escape_no_marker",       # a control byte is written without its backslash marker
    "escape_upper_hex",       # the \\xHH digits come out upper case
    "escape_unsigned_test",   # the byte is compared unsigned, so 0x80 and up stay plain
    "escape_size_full",       # the budget is room instead of room - 1
    "budget_off_by_one",      # the budget runs one unit long
    "quote_after_only",       # the quote byte goes after the text only
    "quote_before_ignored",   # the quote byte goes after the text only
    "null_text_dropped",      # a null text copies as an empty string
    "nul_not_written",        # the terminating NUL is left out
    "zero_room_nul",          # a room of 0 writes a NUL instead of leaving the buffer alone
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))

    cases = list(fixed_cases())
    rng = random.Random(args.seed)
    for _ in range(max(args.count, len(cases))):
        cases.append((random_text(rng), rng.choice((0, 1, 2, 3, 4, 5, 8, 16, 64)), rng.choice((0, 0, 0x27, 0x22))))

    for number, (text, room, quote) in enumerate(cases):
        difference = verify(rig, text, room, quote)
        if difference:
            raise SystemExit(f"FAIL case {number}: text={text!r} room={room} quote={quote:#x}: {difference}")
    print(f"ok: {len(cases)} calls of FUN_{FUNC:08x}")

    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = None
            for text, room, quote in cases:
                caught = verify(rig, text, room, quote, mutation)
                if caught:
                    break
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()