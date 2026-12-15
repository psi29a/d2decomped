# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x664b10 byte first index table of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python byte_first_index_table.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00664b10

`FUN_00664b10` (102 bytes, 0x664b10..0x664b75) takes the record base on the
stack and the count in `EDI`, and ends on `RET 0x4`.

    00664b10  PUSH EBP
    00664b11  MOV EBP,ESP
    00664b13  PUSH 0x100                           ; PUSH 0x100, the fill and the size
    00664b18  PUSH 0x0
    00664b1a  PUSH 0x96d500
    00664b1f  CALL 0x00681ef0                      ; memset, the caller cleans
    00664b24  ADD ESP,0xc
    00664b27  XOR EDX,EDX                          ; the running byte
    00664b29  XOR ECX,ECX                          ; the record index
    00664b2b  TEST EDI,EDI                         ; the count, signed
    00664b2d  JLE 0x00664b56                       ; JLE past the walk
    00664b2f  PUSH ESI
    00664b30  MOV ESI,dword ptr [EBP + 0x8]        ; the record base
    00664b33  ADD ESI,0x1f                         ; ADD ESI,0x1f
    00664b36  MOVZX EAX,byte ptr [ESI]             ; the loop top
    00664b39  CMP EAX,EDX                          ; CMP EAX,EDX
    00664b3b  JL 0x00664b5a                        ; JL to the error arm
    00664b3d  JLE 0x00664b48                       ; JLE past the store
    00664b3f  MOV dword ptr [EAX*0x4 + 0x96d500],ECX ; the store
    00664b46  MOV EDX,EAX
    00664b48  ADD ECX,0x1
    00664b4b  ADD ESI,0xf0                         ; ADD ESI,0xf0
    00664b51  CMP ECX,EDI
    00664b53  JL 0x00664b36                        ; JL to the loop top
    00664b55  POP ESI
    00664b56  POP EBP
    00664b57  RET 0x4
    00664b5a  PUSH 0x5c                            ; PUSH 0x5c
    00664b5c  CALL 0x00408090
    00664b61  PUSH EAX
    00664b62  PUSH 0x6cc837
    00664b67  CALL 0x00408a60
    00664b6c  ADD ESP,0xc
    00664b6f  PUSH -0x1
    00664b71  CALL 0x00681e09                      ; CALL 0x681e09

`FUN_00681EF0` is `memset` and the `ADD ESP,0xc` after the call says the caller
cleaned its three words, so the hook takes none. The stride is `0xf0` and the
byte sits at `+0x1f` of each record. `CMP EAX,EDX` / `JL` is signed and `EDX`
starts at 0, so a byte below the running one is the internal error at line
`0x5c` with the word `0x6CC837`. The store `[EAX*4 + 0x96d500]` runs for a byte
above the running one and only that: an equal byte skips it. The `memset`
clears `0x100` bytes, which is `0x40` dwords, while the store can reach
`0x96d500 + 0x3fc`, so entries 0x40 through 0xff (the upper three quarters)
keep whatever was there.
`XrefsTo 0x664b10` on 2026-12-10 lists one call,
`0066572b -> 00664b10 [UNCONDITIONAL_CALL]`, in `FUN_00664b80`
(`chartemplate_txt_load`, names.tsv), which loads chartemplate.txt.

The emu stub writes `EAX`, `ESP` and `EIP`; `POP ESI` and `POP EBP` put those
two back. The observables are the ordered calls, the seven registers, `ESP`,
how the run ended, the `0x400` bytes of the table and the 0x20 bytes below the
entry `ESP`. `--mutation-check` plants one defect at a time in the model and
requires each of them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

FUNC = 0x664B10
NAME = "byte_first_index_table"
MEMSET = 0x681EF0                           # the caller cleans its three words
ASSERT_CALLER = 0x408090                    # the call site of the line word
DIAGNOSTIC = 0x408A60                       # three words, the caller cleans
EXIT = 0x681E09                             # exit(-1)
LINE = 0x5C                                 # the internal error line
WORD = 0x6CC837                             # the diagnostic's word
TABLE = 0x96D500                            # the dword table the store indexes
TABLE_SIZE = 0x400                          # 256 dwords, the store's reach
CLEAR_SIZE = 0x100                          # what the memset clears
RECORD_AT = 0x1F                            # the byte inside a record
STRIDE = 0xF0                               # record to record
BASE = emu.HEAP + 0x40000                   # the records the stack word names
MEMSET_RETURN = 0x664B24                    # the address the memset CALL left
DIAG_RETURN = 0x664B6C                      # the address the diagnostic CALL left
ASSERT_RETURN = 0x664B61                    # the address the caller CALL left
EXIT_RETURN = 0x664B76                      # the address the exit CALL left
CALL_SITE = 0x664B61                        # what the caller hook answers
SAVED_EBP = 0x1C                            # ENTRY_ESP - 0x4, in the window
FIRST_SLOT = 0x18                           # ENTRY_ESP - 0x8: ESI or 0x100
ZERO_WORD = 0x14                            # ENTRY_ESP - 0xc: 0 or PUSH -0x1
DEST_WORD = 0x10                            # ENTRY_ESP - 0x10: the table or the exit
MEMSET_RETURN_WORD = 0x0C                   # ENTRY_ESP - 0x14: the word or the ret
DIAG_RETURN_WORD = 0x08                     # ENTRY_ESP - 0x18, on the error arm
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                     # machine.call reserves 2 words
FRAME_EBP = ENTRY_ESP - 4                   # PUSH EBP; MOV EBP,ESP
ESP_AFTER_RET = ENTRY_ESP + 8               # RET 0x4 over both words
CALL_LIMIT = 40000
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("55"                                    # PUSH EBP
                      "8bec"                                  # MOV EBP,ESP
                      "6800010000"                            # PUSH 0x100
                      "6a00"                                  # PUSH 0x0
                      "6800d59600"                            # PUSH 0x96d500
                      "e8ccd30100"                            # CALL 0x681ef0
                      "83c40c"                                # ADD ESP,0xc
                      "33d2"                                  # XOR EDX,EDX
                      "33c9"                                  # XOR ECX,ECX
                      "85ff"                                  # TEST EDI,EDI
                      "7e27"                                  # JLE 0x664b56
                      "56"                                    # PUSH ESI
                      "8b7508"                                # MOV ESI,[EBP+0x8]
                      "83c61f"                                # ADD ESI,0x1f
                      "0fb606"                                # MOVZX EAX,[ESI]
                      "3bc2"                                  # CMP EAX,EDX
                      "7c1d"                                  # JL 0x664b5a
                      "7e09"                                  # JLE 0x664b48
                      "890c8500d59600"                        # MOV [EAX*0x4+0x96d500],ECX
                      "8bd0"                                  # MOV EDX,EAX
                      "83c101"                                # ADD ECX,0x1
                      "81c6f0000000"                          # ADD ESI,0xf0
                      "3bcf"                                  # CMP ECX,EDI
                      "7ce1"                                  # JL 0x664b36
                      "5e"                                    # POP ESI
                      "5d"                                    # POP EBP
                      "c20400"                                # RET 0x4
                      "6a5c"                                  # PUSH 0x5c
                      "e82f35daff"                            # CALL 0x408090
                      "50"                                    # PUSH EAX
                      "6837c86c00"                            # PUSH 0x6cc837
                      "e8f43edaff"                            # CALL 0x408a60
                      "83c40c"                                # ADD ESP,0xc
                      "6aff"                                  # PUSH -0x1
                      "e893d20100")                            # CALL 0x681e09
MASK = 0xFFFFFFFF


class Fatal(Exception):
    """The exit(-1) the internal error arm ends on."""


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return (value & MASK).to_bytes(4, "little")


def incoming_of(case):
    """The registers the entry sees: the count in `EDI`."""
    (seed, _, count, _) = case
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x3C000000 + low, "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": count,
            "ebp": 0x2A2A0000 + low}


def bytes_of(case, mutation):
    """The byte each record carries at +0x1f, in record order."""
    (_, _, _, seq) = case
    if mutation == "record_bytes_are_rotated":
        return seq[1:] + seq[:1]
    return seq


def walks(case, mutation):
    """Whether the walk runs: `TEST EDI,EDI` / `JLE` is signed, so a count at
    or below 0 skips it."""
    if mutation == "count_check_missing":
        return True
    return 0 < case[2] < 0x80000000


def scan_of(case, mutation):
    """(the index that trips the error or None, the running byte, the stores
    the walk makes before it stops)."""
    (_, _, count, _) = case
    seq = bytes_of(case, mutation)
    prev = 0
    stores = []
    fatal_at = None
    for index, byte in enumerate(seq):
        below = byte < prev if mutation != "zero_is_not_fatal" else False
        equal_is_bad = mutation == "fatal_on_equal"
        if (below or (equal_is_bad and byte == prev)) and fatal_at is None:
            fatal_at = index
            break
        if byte > prev:
            if mutation != "store_not_made":
                if mutation == "store_index_is_not_the_count":
                    stores.append((byte, index + 1))
                elif mutation == "store_is_at_the_index":
                    stores.append((index, index))
                else:
                    stores.append((byte, index))
            if mutation != "prev_not_updated":
                prev = byte
    if mutation == "loop_runs_to_the_end" and fatal_at is not None:
        fatal_at = None
    return fatal_at, prev, stores


def table_of(case, mutation):
    """The table after the run: cleared for 0x100 bytes, then one dword per
    store."""
    (_, _, count, _) = case
    out = bytearray(pattern(TABLE_SIZE, case[0]))
    if mutation != "table_not_cleared":
        out[0:CLEAR_SIZE] = bytes(CLEAR_SIZE)
    if not walks(case, mutation):
        return bytes(out)
    (_, _, stores) = scan_of(case, mutation)
    for byte, index in stores:
        at = byte * 4
        out[at:at + 4] = dword(index)
    return bytes(out)


def below_of(case, mutation):
    """The 0x20 bytes below the entry ESP: the saved EBP, the first frame slot
    and the words each CALL left."""
    (seed, _, count, _) = case
    incoming = incoming_of(case)
    below = bytearray(pattern(STACK_WINDOW, seed))
    if mutation != "saved_ebp_missing":
        below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    fatal_at = None
    if walks(case, mutation):
        fatal_at = scan_of(case, mutation)[0]
    if fatal_at is not None:
        if mutation != "saved_esi_missing":
            below[FIRST_SLOT:FIRST_SLOT + 4] = dword(incoming["esi"])
        if mutation != "line_word_missing":
            below[ZERO_WORD:ZERO_WORD + 4] = dword(0xFFFFFFFF)
        if mutation != "exit_return_missing":
            below[DEST_WORD:DEST_WORD + 4] = dword(EXIT_RETURN)
        if mutation != "diagnostic_word_missing":
            below[MEMSET_RETURN_WORD:MEMSET_RETURN_WORD + 4] = dword(WORD)
        if mutation != "diagnostic_return_missing":
            below[DIAG_RETURN_WORD:DIAG_RETURN_WORD + 4] = dword(DIAG_RETURN)
        return bytes(below)
    if mutation != "first_slot_missing":
        # Walked: PUSH ESI saved the incoming ESI here. Not walked: the slot
        # still holds the memset size word 0x100 the prologue pushed.
        below[FIRST_SLOT:FIRST_SLOT + 4] = dword(
            incoming["esi"] if walks(case, mutation) else CLEAR_SIZE)
    if mutation != "zero_word_missing":
        below[ZERO_WORD:ZERO_WORD + 4] = dword(0)
    if mutation != "dest_word_missing":
        below[DEST_WORD:DEST_WORD + 4] = dword(TABLE)
    if mutation != "memset_return_missing":
        below[MEMSET_RETURN_WORD:MEMSET_RETURN_WORD + 4] = dword(MEMSET_RETURN)
    return bytes(below)


def model(case, mutation=None):
    """What the entry should leave."""
    (_, _, count, _) = case
    incoming = incoming_of(case)
    registers = dict(incoming)
    calls = [("memset", (TABLE, 0, CLEAR_SIZE))]
    if mutation == "memset_call_missing":
        calls = []
    if mutation == "memset_size_is_not_256":
        calls = [("memset", (TABLE, 0, CLEAR_SIZE - 1))]
    if mutation == "memset_dest_is_not_the_table":
        calls = [("memset", (TABLE + 4, 0, CLEAR_SIZE))]
    walked = walks(case, mutation)
    fatal_at, prev, stores = scan_of(case, mutation)
    if fatal_at is not None:
        calls.append(("caller", (LINE,)))
        site = CALL_SITE
        if mutation == "assert_site_is_not_the_line":
            site = LINE + 1
        calls.append(("diagnostic", (WORD, site, LINE)))
        registers["eax"] = 0                 # the diagnostic stub's answer
        registers["ecx"] = fatal_at
        registers["edx"] = prev
        # ESI still points at the record byte that tripped the JL: the error
        # arm never POPs it back.
        registers["esi"] = BASE + RECORD_AT + fatal_at * STRIDE
        registers["ebp"] = FRAME_EBP         # PUSH EBP; MOV EBP,ESP, no POP EBP
        return {"calls": tuple(calls), "ended": "exit", "exit_value": 0xFFFFFFFF,
                "exit_esp": ENTRY_ESP - 0x10, "registers": registers,
                "esp": ENTRY_ESP - 0x10, "table": table_of(case, mutation),
                "below": below_of(case, mutation)}
    seq = bytes_of(case, mutation)
    # Walked: EAX keeps the last MOVZX byte. Not walked: the walk never runs,
    # so EAX is the memset stub's 0, the last callee to answer before the RET.
    registers["eax"] = seq[-1] if walked and seq else 0
    registers["ecx"] = count if walked else 0
    registers["edx"] = prev
    if mutation == "eax_is_not_the_last_byte":
        registers["eax"] = 0
    if mutation == "ecx_is_not_the_count":
        registers["ecx"] = 0
    if mutation == "edx_is_not_the_running_byte":
        registers["edx"] = 0
    if mutation == "edi_is_not_the_count":
        registers["edi"] = 0
    esp = ENTRY_ESP if mutation == "esp_is_not_after_ret" else ESP_AFTER_RET
    return {"calls": tuple(calls), "ended": "return", "exit_value": None,
            "exit_esp": None, "registers": registers, "esp": esp,
            "table": table_of(case, mutation), "below": below_of(case, mutation)}


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "registers":
        for name in want:
            if got[name] != want[name]:
                return (f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}")
        return "registers differ but no field does"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    if isinstance(got, bytes) and isinstance(want, bytes):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator with the memset and the error trio hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.case = None
        machine.hook(MEMSET, self.on_memset, 0)
        machine.hook(ASSERT_CALLER, self.on_caller, 0)
        machine.hook(DIAGNOSTIC, self.on_diagnostic, 0)
        machine.hook(EXIT, self.on_exit, 0)

    def on_memset(self, current):
        """The memset: the table, the fill and the count."""
        dest = current.arg(0)
        fill = current.arg(1)
        size = current.arg(2)
        self.calls.append(("memset", (dest, fill, size)))
        current.mu.mem_write(dest, bytes(fill & 0xFF for _ in range(min(size, 0x1000))))
        return 0

    def on_caller(self, current):
        """The caller-address hook: the line word, answered with the call
        site."""
        self.calls.append(("caller", (current.arg(0),)))
        return CALL_SITE

    def on_diagnostic(self, current):
        """The diagnostic: the word, the call site and the line."""
        self.calls.append(("diagnostic", (current.arg(0), current.arg(1),
                                          current.arg(2))))
        return 0

    def on_exit(self, current):
        """exit(-1): the run ends here."""
        raise Fatal()

    def run(self, case):
        """(the seed, the record base, the count, the byte per record)."""
        machine = self.machine
        mu = machine.mu
        self.calls = []
        self.case = case
        (_, base, count, seq) = case
        block = bytearray(pattern(RECORD_AT + STRIDE * min(max(count, 1), 16) + 1,
                                  case[0]))
        for index, byte in enumerate(seq):
            block[RECORD_AT + STRIDE * index] = byte
        mu.mem_write(base, bytes(block))
        mu.mem_write(TABLE, pattern(TABLE_SIZE, case[0]))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, case[0]))
        incoming = incoming_of(case)
        try:
            machine.call(FUNC, base, limit=CALL_LIMIT,
                         regs=dict((name, incoming[name]) for name in REGISTERS))
            ended = "return"
        except Fatal:
            ended = "exit"
        return {"calls": tuple(self.calls), "ended": ended,
                "exit_value": 0xFFFFFFFF if ended == "exit" else None,
                "exit_esp": mu.reg_read(UC_X86_REG_ESP) if ended == "exit" else None,
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "table": bytes(mu.mem_read(TABLE, TABLE_SIZE)),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                           STACK_WINDOW))}


REGISTER = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
            "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
            "ebp": UC_X86_REG_EBP}

MUTATIONS = ("memset_call_missing", "memset_size_is_not_256",
             "memset_dest_is_not_the_table", "count_check_missing",
             "zero_is_not_fatal", "fatal_on_equal", "record_bytes_are_rotated",
             "store_not_made", "store_index_is_not_the_count",
             "store_is_at_the_index", "prev_not_updated",
             "loop_runs_to_the_end", "assert_site_is_not_the_line",
             "eax_is_not_the_last_byte", "ecx_is_not_the_count",
             "edx_is_not_the_running_byte", "edi_is_not_the_count",
             "esp_is_not_after_ret", "table_not_cleared",
             "saved_ebp_missing", "saved_esi_missing", "first_slot_missing",
             "zero_word_missing", "dest_word_missing", "memset_return_missing",
             "line_word_missing", "exit_return_missing",
             "diagnostic_word_missing", "diagnostic_return_missing")


def fixed_cases():
    """Five shapes: a rising run, a run with a repeat, no records, a count of
    -1 and a run that falls."""
    return [(11, BASE, 3, (0x10, 0x20, 0x30)),
            (12, BASE, 4, (0x00, 0x00, 0x40, 0x40)),
            (13, BASE, 0, ()),
            (14, BASE, -1 & MASK, ()),
            (15, BASE, 3, (0x30, 0x20, 0x10))]


def random_case(rng):
    """The seed, the record base, the count and one byte per record. A count
    the signed TEST/JLE skips (0 or negative) carries no bytes, so the walk
    never reads them; a walked count gets exactly that many."""
    count = rng.choice((0, 1, 2, 3, 4, 8, -1 & MASK))
    if not 0 < count < 0x80000000:
        return (rng.getrandbits(24), BASE, count, ())
    step = rng.choice((0, 1, 8, 0x40))
    first = rng.choice((0x00, 0x01, 0x10, 0x80))
    seq = tuple((first + step * index) & 0xFF for index in range(count))
    if rng.choice((0, 1)) and count > 1:
        seq = tuple(rng.choice((0x00, 0x10, 0x20, 0x80, 0xFF))
                    for _ in range(count))
    return (rng.getrandbits(24), BASE, count, seq)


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
        for key in want:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} count={case[2]:d} "
                        f"{key}: {describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if want["ended"] == "return" and eip != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{eip:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    exe = options.exe or Path(os.environ.get("D2D_GAME_EXE", ""))
    if not exe or not Path(exe).is_file():
        raise SystemExit("pass --exe /path/to/game.exe (1.14d)")
    digest = hashlib.sha256(Path(exe).read_bytes()).hexdigest()
    if digest != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d (sha256 {digest})")
    message = check(exe, options.seed, options.count)
    if message:
        raise SystemExit(f"FAIL {message}")
    print(f"ok: {max(options.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} {NAME} "
          f"({len(fixed_cases())} of them fixed)")
    if options.mutation_check:
        for name in MUTATIONS:
            message = check(exe, options.seed, options.count, name)
            if message:
                print(f"caught FUN_{FUNC:08x}.{name}: {message}")
            else:
                print(f"MUTATION NOT CAUGHT: {name}")
                raise SystemExit(f"FUN_{FUNC:08x}.{name} is not caught")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    raise SystemExit(main())
