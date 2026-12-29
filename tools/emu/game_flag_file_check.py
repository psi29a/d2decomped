# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's one-shot flag file check at FUN_0044dbe0 against a model of it.

Run: cd tools/emu && ./.venv/bin/python game_flag_file_check.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0044dbe0

    0044dbe0  PUSH EBP                       ; a frame of its own and two local words
    0044dbe1  MOV EBP,ESP
    0044dbe3  SUB ESP,0x8
    0044dbe6  CMP dword ptr [0x007a05fc],0x0 ; done once already: nothing else happens
    0044dbed  JNZ 0x0044dc2f
    0044dbef  PUSH 0x1                       ; the open's mode word ...
    0044dbf1  LEA EAX,[EBP + -0x8]
    0044dbf4  PUSH EAX                       ; ... and the pointer its answer goes to
    0044dbf5  MOV EDX,0x6d5dc0               ; "Data\\Local\\Color.txt"
    0044dbfa  XOR ECX,ECX
    0044dbfc  CALL 0x00516e46                ; the open (dt1.md:55 reads this helper)
    0044dc01  TEST EAX,EAX
    0044dc03  JZ 0x0044dc2f                  ; a failed open does nothing more
    0044dc05  MOV EDX,dword ptr [EBP + -0x8]
    0044dc08  PUSH 0x1                       ; one byte ...
    0044dc0a  LEA ECX,[EBP + -0x1]
    0044dc0d  PUSH ECX                       ; ... into that other local word
    0044dc0e  XOR ECX,ECX
    0044dc10  CALL 0x00516f85                ; the read (the same wrapper dt1.md:57 has)
    0044dc15  MOV EDX,dword ptr [EBP + -0x8]
    0044dc18  XOR ECX,ECX
    0044dc1a  CALL 0x00516e84                ; the close, with that handle
    0044dc1f  CMP byte ptr [EBP + -0x1],0x31
    0044dc23  JNZ 0x0044dc2f
    0044dc25  MOV dword ptr [0x007a05fc],0x1 ; the flag, on a '1' and nothing else
    0044dc2f  MOV ESP,EBP
    0044dc31  POP EBP
    0044dc32  RET

(`Disasm 0044DBE0..0044DC90` and `Disasm 00516F85..00516FE0`, read on 2026-12-22;
`DumpBytes 006D5DC0..006D5DE0` gives that name as "Data\\Local\\Color.txt", NUL at
0x6d5dd4. dt1.md:55 and :57 read `FUN_00516e46(name, &handle, 0)`, the read
wrapper and the close; names.tsv:552 already has this row and frontier-ring.md:220
cites it, its "the name in the local buffer isn't set here" being what
`MOV EDX,0x6d5dc0` settles. `XrefsTo 0044dbe0` gives one caller, 0x44e261 in
`FUN_0044e200` (names.tsv:562, the boot sequence); `DumpBytes`/`XrefsTo` of
DAT_007a05fc show nothing else reading or writing it here.)

The claim is that this runs once: with DAT_007a05fc already set it does nothing at
all. Otherwise it opens "Data\\Local\\Color.txt" with mode 1 and a pointer for its
answer, does nothing more when that answer is zero, otherwise reads one byte into
the other local word, closes the handle and sets DAT_007a05fc to 1 only when that
byte is '1'. It writes no memory of its own beyond that flag. The three helpers are
hooked, so their own work is outside this claim; the open answers a value per case
and writes it through its pointer, and the read writes one byte per case. The
observables are every call in order with its arguments, the seven registers at
exit, `ESP`, that flag with two witness words on each side of it, and the frame's
words below the entry. `--mutation-check` plants one defect at a time in the model:
`guard_ignored`, `guard_inverted`, `open_answer_not_tested`, `name_not_passed`,
`open_mode_wrong`, `read_count_wrong`, `close_skipped`, `close_gets_the_pointer`,
`flag_set_on_any_byte`, `flag_never_set`, `flag_cleared_instead`,
`test_against_the_handle`, `ecx_left_nonzero`, `edx_left_as_incoming`,
`stack_word_left_behind` and `window_unmodelled`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EBP, UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

FUNC = 0x44DBE0                            # no arguments at all; it reads one global
FLAG = 0x7A05FC                            # the word it sets once
WITNESS_OFFSETS = (-4, -8, 4, 8)           # four words around it, which nothing here touches
NAME = 0x6D5DC0                            # "Data\Local\Color.txt"
OPEN_FILE = 0x516E46                       # (name in EDX, pointer and mode on the stack)
READ_FILE = 0x516F85                       # (handle in EDX, pointer and count on the stack)
CLOSE_FILE = 0x516E84                      # (the handle in EDX)
MODE = 1                                   # the open's mode word and the read's count
BYTE_ONE = 0x31                            # the only byte that sets the flag
WITNESS = (0xD00, 0xE00, 0xF00, 0xA00)     # the words planted around the flag
POINTER_WORD = -12                        # [EBP-0x8], where the open's answer goes
BYTE_WORD = -5                            # [EBP-0x1], where the read leaves its byte
OPEN_RETURN = 0x44DC01                     # where its three CALLs return to; those words outlive them
READ_RETURN = 0x44DC15
CLOSE_RETURN = 0x44DC1F
CLOSE_ANSWER = 1                               # what the close hook answers, and EAX keeps
WINDOW_DEPTH = 0x18                        # the frame's words below this call's entry, and the pushes
CALL_LIMIT = 20_000
ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4    # this call's own return word
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
CONSTANTS = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
             "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
             "ebp": UC_X86_REG_EBP}
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


def mask(value):
    return value & 0xFFFFFFFF


def pattern(size, seed):
    """Bytes with no zero in them, so a written word shows anywhere."""
    return bytes((((index * 7 + seed) & 0x7F) | 0x80) for index in range(size))


def witnesses():
    """The four words around the flag: their addresses and what each case plants there."""
    return [(FLAG + offset, WITNESS[index]) for index, offset in enumerate(WITNESS_OFFSETS)]


def path_of(case, mutation=None):
    """Which of its three paths a case takes: the guard, a failed open, or the read and close."""
    if case["flag"] != 0:
        return "guard" if mutation not in ("guard_ignored", "guard_inverted") else (
            "open" if mutation == "guard_ignored" else "guard")
    if mutation == "guard_inverted":
        return "guard"
    return "open" if case["handle"] != 0 or mutation == "open_answer_not_tested" else "fail"


def calls_of(case, mutation=None):
    """Every call it makes, in order: its arguments and each pointer as an offset from the entry."""
    records = []
    if path_of(case, mutation) != "guard":
        name = NAME if mutation != "name_not_passed" else 0
        mode = MODE if mutation != "open_mode_wrong" else 0
        records.append(("open", mask(name), POINTER_WORD, mask(mode)))
        if path_of(case, mutation) == "open":
            count = MODE if mutation != "read_count_wrong" else 0
            records.append(("read", mask(case["handle"]), BYTE_WORD, mask(count)))
            if mutation != "close_skipped":
                edx = case["handle"]
                if mutation == "close_gets_the_pointer":
                    edx = ENTRY_ESP + POINTER_WORD                   # the pointer instead of the handle
                records.append(("close", mask(edx), None, None))
    return records


def flag_after(case, mutation=None):
    """What DAT_007a05fc holds once it is done."""
    if path_of(case, mutation) != "open":
        return case["flag"]
    sets_it = case["byte"] == BYTE_ONE
    if mutation == "flag_set_on_any_byte":
        sets_it = True
    elif mutation == "flag_never_set":
        sets_it = False
    elif mutation == "test_against_the_handle":                      # that byte never read
        sets_it = mask(case["handle"]) & 0xFF == BYTE_ONE
    if not sets_it:
        return case["flag"]
    return 1 if mutation != "flag_cleared_instead" else 0


def incoming_of(case):
    """The registers its caller leaves behind; this function reads none of them but the flag."""
    seed = case["seed"]
    return {"eax": mask(0x0F00CA00 + seed), "ebx": mask(0x2B000000 + seed), "ecx": mask(0x31000000 + seed),
            "edx": mask(0x55000000 + seed), "esi": mask(0x60000000 + seed), "edi": mask(0x12000000 + seed),
            "ebp": mask(0x7FFE0000 + seed)}


def registers_of(case, mutation=None):
    """Its registers at exit: EAX the last answer, ECX zero past that first XOR and EDX the name."""
    outgoing = incoming_of(case)
    path = path_of(case, mutation)
    if path == "guard":
        return outgoing
    outgoing["ecx"] = mask(0xBEEF_0000 + case["seed"]) if mutation == "ecx_left_nonzero" else 0
    outgoing["eax"] = mask(case["handle"])                           # the open's answer, on that path
    if path == "open":
        outgoing["eax"] = CLOSE_ANSWER                               # past it, the close's
        outgoing["edx"] = ((ENTRY_ESP + POINTER_WORD) if mutation == "close_gets_the_pointer"
                           else mask(case["handle"]))                # the handle it reloaded for the close
    else:
        outgoing["edx"] = NAME if mutation != "edx_left_as_incoming" else incoming_of(case)["edx"]
    return outgoing


def expected_window(case, mutation=None):
    """The frame's words below the entry: its pattern with the handle and that byte in it."""
    image = bytearray(pattern(WINDOW_DEPTH + 4, case["seed"]))
    if mutation == "window_unmodelled":
        return bytes(image)

    def put(offset_below, data):
        start = WINDOW_DEPTH - offset_below
        image[start:start + len(data)] = data

    path = path_of(case, mutation)
    put(4, mask(incoming_of(case)["ebp"]).to_bytes(4, "little"))      # PUSH EBP and nothing else of it
    if path == "open":
        put(-POINTER_WORD, mask(case["handle"]).to_bytes(4, "little"))  # the handle it wrote there ...
        put(-BYTE_WORD, bytes([mask(case["byte"])]))                    # ... and the byte the read left
        put(16, CLOSE_RETURN.to_bytes(4, "little"))                    # the close's return word last
        put(20, (ENTRY_ESP + BYTE_WORD).to_bytes(4, "little"))         # the read's own two pushes
        put(24, READ_RETURN.to_bytes(4, "little"))
    elif path == "fail":
        put(16, MODE.to_bytes(4, "little"))                            # the open's two pushes and word
        put(20, (ENTRY_ESP + POINTER_WORD).to_bytes(4, "little"))
        put(24, OPEN_RETURN.to_bytes(4, "little"))
    image[WINDOW_DEPTH:WINDOW_DEPTH + 4] = (emu.RET_MAGIC).to_bytes(4, "little")   # this call's return
    if mutation == "stack_word_left_behind":
        image[WINDOW_DEPTH + 4:WINDOW_DEPTH + 8] = (0).to_bytes(4, "little")
    return bytes(image)


def fixed_cases():
    """The flag already set, a failed open, and each byte that does or does not set it."""
    def case(number, flag, handle, byte):
        seed = mask(0x700 * number + 29)
        return {"seed": seed, "flag": mask(flag), "handle": mask(handle), "byte": mask(byte)}

    return (case(0, 1, emu.HEAP + 0x400000, BYTE_ONE),              # the guard: nothing runs
            case(1, 0xDEAD_BEEF, emu.HEAP + 0x400004, 0x30),        # any other set flag as well
            case(2, 0, 0, BYTE_ONE),                                # the open fails: no read, no close
            case(3, 0, emu.HEAP + 0x400008, BYTE_ONE),              # '1': the flag is set
            case(4, 0, emu.HEAP + 0x40000C, 0x30),                  # '0' and '9': it stays as it was
            case(5, 0, emu.HEAP + 0x400010, 0x00),                  # an empty file's NUL byte
            case(6, 0, emu.HEAP + 0x400014, 0xFF))                  # and a byte above it


def random_case(rng):
    """Any flag value, any open answer and any byte the read might leave."""
    seed = mask(rng.getrandbits(24))
    handles = (0, emu.HEAP + 0x40_0000 + rng.randrange(16) * 4)
    return {"seed": seed, "flag": mask(rng.choice((0, rng.getrandbits(32)))),
            "handle": mask(rng.choice(handles)),
            "byte": mask(rng.choice((BYTE_ONE, rng.getrandbits(8), 0x00)))}


class Rig:
    """One emulator with the three file helpers hooked; each answers and writes what a case says."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        self.planted = None
        self.machine.hook(OPEN_FILE, lambda machine: self.on_open(machine), 2)
        self.machine.hook(READ_FILE, lambda machine: self.on_read(machine), 2)
        self.machine.hook(CLOSE_FILE, lambda machine: self.on_close(machine), 0)

    def plant(self, case):
        """The flag, its four witnesses and a fresh window under this call's entry."""
        machine = self.machine
        for address, value in witnesses():
            machine.w32(address, mask(value))
        machine.w32(FLAG, mask(case["flag"]))
        machine.mu.mem_write(ENTRY_ESP - WINDOW_DEPTH, pattern(WINDOW_DEPTH + 4, case["seed"]))
        self.planted = case
        self.calls = []

    def offset_of(self, pointer):
        return pointer - ENTRY_ESP                                   # the frame's own words only

    def on_open(self, machine):
        """The open: the name in EDX and its pointer and mode; it writes a handle there."""
        mu = machine.mu
        pointer = machine.arg(0)
        self.calls.append(("open", mask(mu.reg_read(CONSTANTS["edx"])), self.offset_of(pointer),
                           machine.arg(1)))
        handle = mask(self.planted["handle"])
        if handle:                                                    # a failed open writes nothing
            mu.mem_write(pointer, handle.to_bytes(4, "little"))
        return handle

    def on_read(self, machine):
        """The read: the handle in EDX and its pointer and count; it writes one byte there."""
        mu = machine.mu
        pointer = machine.arg(0)
        self.calls.append(("read", mask(mu.reg_read(CONSTANTS["edx"])), self.offset_of(pointer),
                           machine.arg(1)))
        mu.mem_write(pointer, bytes([mask(self.planted["byte"])]))
        return mask(self.planted["handle"])

    def on_close(self, machine):
        """The close: nothing but the handle in EDX."""
        self.calls.append(("close", mask(machine.mu.reg_read(CONSTANTS["edx"])), None, None))
        return 1

    def run(self, case):
        """Plant the case, call and gather what it leaves behind."""
        self.plant(case)
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(case)
        machine.call(FUNC, limit=CALL_LIMIT, regs={name: incoming[name] for name in REGISTERS})
        return {"calls": list(self.calls),
                "registers": {name: mask(mu.reg_read(CONSTANTS[name])) for name in REGISTERS},
                "esp": mask(mu.reg_read(UC_X86_REG_ESP)),
                "flag": mask(int.from_bytes(mu.mem_read(FLAG, 4), "little")),
                "witnesses": {address: int.from_bytes(mu.mem_read(address, 4), "little")
                               for address, value in witnesses()},
                "window": bytes(mu.mem_read(ENTRY_ESP - WINDOW_DEPTH, WINDOW_DEPTH + 4))}


def check(rig, cases, mutation=None):
    """Run every case; a message on the first difference, else None."""
    for number, case in enumerate(cases):
        got = rig.run(case)
        where = (f"case {number} FUN_{FUNC:08x} flag={case['flag']:#x} handle={'null' if not case['handle'] else 'set'} "
                 f"byte={case['byte']:#02x}")
        want_calls = calls_of(case, mutation)
        if got["calls"] != want_calls:
            return f"{where} calls: got={got['calls']} want={want_calls}"
        for name, expected_word in registers_of(case, mutation).items():
            if got["registers"][name] != mask(expected_word):
                return (f"{where} {name.upper()}: got={got['registers'][name]:#x} "
                        f"want={mask(expected_word):#x}")
        want_esp = ENTRY_ESP + (8 if mutation == "stack_word_left_behind" else 4)
        if got["esp"] != want_esp:
            return f"{where} esp: got={got['esp']:#x} want={want_esp:#x}"
        want_flag = flag_after(case, mutation)
        if got["flag"] != want_flag:
            return f"{where} {FLAG & 0xFF_FFFF:#x}: got={got['flag']:#x} want={want_flag:#x}"
        for address, planted in witnesses():
            if got["witnesses"][address] != mask(planted):
                return (f"{where} witness {address & 0xFF_FFFF:#x}: got={got['witnesses'][address]:#x} "
                        f"want={mask(planted):#x}")
        want_window = expected_window(case, mutation)
        if got["window"] != want_window:
            found = got["window"]
            position = next(offset for offset in range(len(want_window))
                            if found[offset] != want_window[offset])
            return (f"{where} window: byte {position:#x}: got={found[position]:#02x} "
                    f"want={want_window[position]:#02x}")
    return None


MUTATIONS = ("guard_ignored", "guard_inverted", "open_answer_not_tested", "name_not_passed",
             "open_mode_wrong", "read_count_wrong", "close_skipped", "close_gets_the_pointer",
             "flag_set_on_any_byte", "flag_never_set", "flag_cleared_instead",
             "test_against_the_handle", "ecx_left_nonzero", "edx_left_as_incoming",
             "stack_word_left_behind", "window_unmodelled")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    arguments = parser.parse_args()
    if arguments.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = arguments.exe
    if exe is None:
        environment = os.environ.get("D2_GAME_EXE") or os.environ.get("D2D_GAME_EXE")
        exe = Path(environment) if environment else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(Path(exe).read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rng = random.Random(arguments.seed)
    rig = Rig(str(exe))
    fixed = fixed_cases()
    cases = list(fixed)
    while len(cases) < arguments.count:
        cases.append(random_case(rng))
    difference = check(rig, cases)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} game_flag_file_check ({len(fixed)} of them fixed)")
    if arguments.mutation_check:
        for mutation in MUTATIONS:
            difference = check(rig, cases, mutation)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {mutation}")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {difference[:140]}")


if __name__ == "__main__":
    main()