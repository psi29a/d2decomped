# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004330a0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python menu_message_lines.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004330a0

`FUN_004330a0` (0x4330a0..0x433125, 134 bytes, `RET 8`, the callee cleaning
its two stack words):

    PUSH EBP ; MOV EBP,ESP ; SUB ESP,0x800 ; PUSH ESI ; PUSH EDI
    XOR EAX,EAX ; MOV ECX,0x200 ; LEA EDI,[EBP-0x800] ; STOSD.REP
                                                     ; zero the 0x800-byte buffer
    PUSH 0x400 ; LEA ECX,[EBP-0x800] ; CALL 0x00526790   ; the copy hook below
    CMP word ptr [EBP-0x800],0 ; LEA ESI,[EBP-0x800] ; MOV EDX,ESI ; JZ done
    loop: CMP word ptr [ESI],0xa ; JNZ next       ; a '\n' word
      MOV EAX,[EBP + 0xc]          ; the colour argument
      MOV ECX,[EBP + 0x8]          ; the box control
      PUSH 0x0 ; PUSH EBX ; PUSH EAX
      MOV word ptr [ESI],0x0       ; the '\n' becomes the line's end
      CALL 0x004fc9b0              ; add the line EDX..ESI to the box
      LEA EDX,[ESI + 0x2]          ; the next line starts after it
    next: ADD ESI,0x2 ; CMP word ptr [ESI],0 ; JNZ loop
    done: CMP EDX,ESI ; JNC out    ; nothing left past the last line start
      MOV ECX,[EBP + 0xc] ; PUSH 0x0 ; PUSH EBX ; PUSH ECX
      MOV ECX,[EBP + 0x8] ; CALL 0x004fc9b0        ; the trailing line EDX..ESI
    out: POP EDI ; MOV EAX,0x1 ; POP ESI ; MOV ESP,EBP ; POP EBP ; RET 0x8

So the text arrives in EDX and is copied into the 0x800-byte stack buffer by
`FUN_00526790` (`(destination, text, count)`, `RET 4`, the copy contract
`tools/emu/bnet_message_box.py` hooks); an empty buffer draws nothing. The
buffer is then scanned word by word: each `'\n'` becomes the end of its line,
the line runs from the last line start (EDX) to that word, and
`FUN_004fc9b0` (`RET 0xc`, the box in ECX, the line in EDX, the first stack
word the colour — frontend-mainmenus.md, chatdlg-panel-build.md) takes it with
the incoming EBX as the second stack word and 0 as the third. Whatever is
left past the last line start comes in one final call when that remainder is
non-empty (EDX < ESI). The function itself draws nothing and returns 1 on both
arms. XrefsTo 0x4330a0 on 2026-12-16 lists 14 calls, which sit in the message
box builders `FUN_00433130`, `FUN_004331c0`, `FUN_004332b0`, `FUN_00433380`,
`FUN_00433460`, `FUN_00434e00` and `FUN_00435180` (frontend-mainmenus.md
"Message boxes", tcpip-menu.md): the box control, the colour (0 or 4) and the
text pointer are the case's inputs.

The two callees are hooked (`machine.hook`, 1 and 3 stack words: the copy
pops its count with `RET 4`, the line add with `RET 0xc`). The copy hook
records the source pointer and the count and writes the case's text as
UTF-16LE with a wide NUL; the line-add hook records the box, the decoded line
and the three stack words. The observables of a case are those events in
order, `EAX` and the return. The fixed cases put an empty text, one line,
two lines, a trailing `'\n'`, a leading `'\n'`, an empty middle line, a
`'\r\n'` pair, a lone `'\r'`, non-ASCII characters, ten lines and a passed-in
EBX. `--mutation-check` plants one defect at a time in the model.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4330A0
COPY = 0x526790                   # FUN_00526790 (destination, text, count), RET 4
DRAW = 0x4FC9B0                   # FUN_004fc9b0 (box, line, colour, EBX, 0), RET 0xc
COPY_COUNT = 0x400                # the count the call pushes
SRC_SIZE = 0x1000                 # the region holding the case's text
BUFFER_MAX = 0x800                # the stack buffer's size, for the line scan
CALL_LIMIT = 100000


class Rig:
    """One emulator; each case writes its text to the source region, then
    calls the function with the box, the colour and the EBX to pass through."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.src = self.machine.alloc(SRC_SIZE)
        self.machine.hook(COPY, self.on_copy, 1)
        self.machine.hook(DRAW, self.on_draw, 3)
        self.events = None
        self.text_bytes = b""

    def on_copy(self, e):
        destination = e.mu.reg_read(UC_X86_REG_ECX)
        source = e.mu.reg_read(UC_X86_REG_EDX)
        self.events.append(("copy", source, e.arg(0)))
        e.mu.mem_write(destination, self.text_bytes)
        return 0

    def on_draw(self, e):
        box = e.mu.reg_read(UC_X86_REG_ECX)
        pointer = e.mu.reg_read(UC_X86_REG_EDX)
        data = bytes(e.read(pointer, BUFFER_MAX))
        end = BUFFER_MAX
        for i in range(0, BUFFER_MAX - 1, 2):     # word-aligned: the lines
            if data[i] == 0 and data[i + 1] == 0:  # start on word edges
                end = i
                break
        line = data[:end].decode("utf-16-le")
        self.events.append(("draw", box, line, e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def run(self, case):
        """(text, box, colour, ebx, src): write the text, call FUN_004330a0
        and return the events, the answer and whether it returned."""
        text, box, colour, ebx, src = case
        machine = self.machine
        encoded = text.encode("utf-16-le")
        self.text_bytes = encoded + b"\0\0"
        machine.mu.mem_write(src, encoded + bytes(SRC_SIZE - len(encoded)))
        self.events = []
        answer = machine.call(FUNC, box, colour, edx=src,
                              regs={"ebx": ebx}, limit=CALL_LIMIT)
        eip = machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            raise RuntimeError(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
        return {"returned": True, "eax": answer, "events": list(self.events)}


def split_lines(text, mutation):
    """The lines the word scan draws: each '\\n' ends its line (the line runs
    from the last line start to that word), and a non-empty remainder past
    the last start comes in one final call."""
    if text == "":
        return [""] if mutation == "empty_draws" else []
    if mutation == "cr_also_splits":
        pieces = text.replace("\r", "\n").split("\n")
    else:
        pieces = text.split("\n")
    lines = []
    for piece in pieces[:-1]:
        if mutation == "newline_kept":
            piece += "\n"
        lines.append(piece)
    remainder = pieces[-1]
    if remainder != "" or mutation == "trailing_empty_draw":
        lines.append(remainder)
    if mutation == "skip_empty_lines":
        lines = [line for line in lines if line != ""]
    elif mutation == "only_first_line":
        lines = lines[:1]
    return lines


def model(case, mutation=None):
    """What FUN_004330a0 should do, from the disassembly and the case only."""
    text, box, colour, ebx, src = case
    events = [("copy", src, 0x800 if mutation == "copy_count_800"
               else COPY_COUNT)]
    for line in split_lines(text, mutation):
        if mutation == "box_colour_swapped":
            drawn_box, drawn_colour = colour, box
        else:
            drawn_box, drawn_colour = box, colour
        if mutation == "colour_zero":
            drawn_colour = 0
        if mutation == "ebx_zero":
            passed = 0
        else:
            passed = ebx
        third = 1 if mutation == "third_arg_one" else 0
        events.append(("draw", drawn_box, line, drawn_colour, passed, third))
    answer = 0 if mutation == "return_zero" else 1
    return {"returned": True, "eax": answer, "events": events}


MUTATIONS = ("empty_draws", "skip_empty_lines", "trailing_empty_draw",
             "newline_kept", "only_first_line", "cr_also_splits",
             "box_colour_swapped", "colour_zero", "ebx_zero", "third_arg_one",
             "copy_count_800", "return_zero")

OBSERVABLES = ("returned", "eax", "events")


def fixed_cases(rig):
    """An empty text, one line, two lines, a trailing '\\n', a leading '\\n',
    an empty middle line, a '\\r\\n' pair, a lone '\\r' with a passed-in EBX,
    non-ASCII characters, ten lines, and a long first line; the boxes 0xe9
    and 0xea and the colours 0 and 4 the message builders pass."""
    s = rig.src
    return [
        ("", 0xE9, 0, 0, s),
        ("ab", 0xEA, 4, 0, s),
        ("ab\ncd", 0xE9, 0, 0, s),
        ("ab\n", 0xE9, 0, 0, s),
        ("\n", 0xE9, 4, 0, s),
        ("a\n\nb", 0xEA, 0, 0, s),
        ("\nab", 0xE9, 0, 0, s),
        ("ab\r\ncd", 0xE9, 0, 0, s),
        ("a\rb", 0xE9, 4, 0x12345678, s),
        ("ë\nx", 0xEA, 0, 0, s),
        ("a\n" * 9 + "end", 0xE9, 4, 0, s),
        ("x" * 100 + "\n" + "y" * 50, 0xEA, 0, 0, s),
    ]


def random_case(rng, rig):
    """Short texts from fragments (letters, '\\n', '\\r', a non-ASCII
    character), the boxes the builders use, the colours 0 and 4 and an EBX
    that is zero, small or random."""
    pieces = ["a", "b", "x", "ë", "\n", "\n", "\r", " cd", "ab"]
    text = "".join(rng.choice(pieces) for _ in range(rng.randint(0, 12)))
    box = rng.choice([0xE9, 0xEA, 0xF3, 0xF6])
    colour = rng.choice([0, 4])
    ebx = rng.choice([0, 0x1234, rng.getrandbits(32)])
    return (text, box, colour, ebx, rig.src)


def describe(key, got, want):
    if key == "events":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"event[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases(rig)
    while len(cases) < count:
        cases.append(random_case(rng, rig))
    rig.cases_run = len(cases)                    # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=60)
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} menu_message_lines")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
