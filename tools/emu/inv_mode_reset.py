# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's inv_mode_reset FUN_00487b30 against a model written from its disassembly.

Run: cd tools/emu && ./.venv/bin/python inv_mode_reset.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00487b30

    00487b30  MOV ECX,[0x007bcb04]           ; the DC6 handle this function may free
    00487b36  PUSH EBX
    00487b37  XOR EBX,EBX                    ; zero, and the value it writes with
    00487b39  CMP ECX,EBX                    ; a test of that handle against nothing
    00487b3b  MOV [0x007bcbf0],EBX           ; five words and one byte cleared whatever it held ...
    00487b41  MOV byte ptr [0x007bcc04],BL   ; ... the low byte of 0x7bcc04 alone
    00487b47  MOV [0x007bce30],EBX
    00487b4d  MOV [0x007bca4c],EBX
    00487b53  MOV [0x007bcbd8],EBX
    00487b59  JZ 0x00487b66                  ; nothing there: the free is skipped
    00487b5b  CALL 0x00478a00                ; ECX still that handle; its one exit is `RET` at 0x478a1e
    00487b60  MOV [0x007bcb04],EBX           ; only then does the handle slot go
    00487b66  MOV [0x007bca48],EBX           ; this word goes either way
    00487b6c  POP EBX
    00487b6d  RET

(`Disasm 00487B30..00487BA0`, 20 instructions, read on 2026-12-21; this entry ends at the `RET` of
0x487b6d and two one-line helpers follow at 0x487b70.) No argument and no frame: EBX is saved and put
back, every write is that zero, and the compare's flags survive the four stores between it and the
`JZ`. names.tsv:1084 and unnamed-frontier.md:132 carry this name; `XrefsTo 00487b30` on 2026-12-21
lists three call sites, 0x4557a4 in FUN_00455720, 0x4b88cf in FUN_004b8730 and 0x4b89a0 in
FUN_004b8940.

Four windows of game.exe's own data are planted around those addresses with no zero byte in them and
compared whole afterwards, so a store that misses, lands a byte off or clears a neighbour shows. That
callee is hooked with the word its caller leaves for nothing, recording the handle it was given and
the slot as it read it at that moment; on the skip path it never runs. Observables: that log, the
four windows, seven registers and `ESP`. Fixed cases walk a handle of zero, one, a negative-looking
word and all ones; random cases draw those. `--mutation-check` plants one defect at a time in the
model: `free_not_called`, `free_always_called`, `handle_slot_written_first`,
`low_word_one_byte_off`, `word_a48_left`, `word_a4c_left`, `word_cbd8_left`, `word_cbf0_left`,
`word_ce30_left`, `byte_left`, `byte_written_as_a_word`, `handle_set_to_minus_one`,
`eax_left_as_it_came`, `ebx_not_restored`, `ecx_clobbered`, `edx_clobbered`, `esi_clobbered`,
`edi_clobbered`, `ebp_clobbered`, `esp_off_by_four` and `data_window_touched`.

d2d has no counterpart of this reset compared here (not compared).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

FUNC = 0x487B30                          # inv_mode_reset: no argument and no frame
FREE = 0x478A00                          # its one exit is a bare RET, so nothing is popped here
FREE_RETURNS_TO = 0x487B60               # the word that call leaves under the saved EBX
HANDLE_SLOT = 0x7BCB04                   # the DC6 handle, read first and cleared only on that path
WORD_LOW_ONE = 0x7BCA48                  # the word cleared either way
WORD_LOW_TWO = 0x7BCA4C
WORD_THIRD = 0x7BCBD8
WORD_FOURTH = 0x7BCBF0
BYTE_SLOT = 0x7BCC04                     # one byte of that dword, and nothing beside it
WORD_FIFTH = 0x7BCE30

WINDOWS = ((0x7BCA40, 0x20), (0x7BCB00, 0x10), (0x7BCBD0, 0x50), (0x7BCE20, 0x20))
SLOTS = (WORD_LOW_ONE, WORD_LOW_TWO, HANDLE_SLOT, WORD_THIRD, WORD_FOURTH, BYTE_SLOT, WORD_FIFTH)
LEFT_ALONE = {WORD_LOW_ONE: "word_a48_left", WORD_LOW_TWO: "word_a4c_left",
              WORD_THIRD: "word_cbd8_left", WORD_FOURTH: "word_cbf0_left",
              WORD_FIFTH: "word_ce30_left"}

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MASK32 = 0xFFFFFFFF
CALL_LIMIT = 1000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where a plain return leaves the stack
STACK_DEPTH = 0x40                                # the words below that, planted and compared
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """Bytes with no zero in them, so a written zero shows anywhere."""
    return bytes((((index * 7 + seed) & 0x7F) | 0x80) for index in range(size))


def mask(value):
    return value & MASK32


def incoming_of(seed):
    """The registers a caller leaves behind; this function saves only EBX."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


class Case:
    """The handle in that slot and the seed its windows are filled from."""

    def __init__(self, handle=0, seed=1):
        self.handle = mask(handle)
        self.seed = seed

    def __repr__(self):
        return f"handle {self.handle:#x} seed {self.seed}"

    def planted(self, slot):
        """What that slot holds before the run: a different nonzero word in each one."""
        if slot == HANDLE_SLOT:
            return self.handle
        return mask(0x101 * (SLOTS.index(slot) + 1) + self.seed)

    def windows(self):
        """Each window's bytes with this case's words in their slots."""
        filled = []
        for start, size in WINDOWS:
            data = bytearray(pattern(size, mask(self.seed + start)))
            for slot in SLOTS:
                if start <= slot < start + size:
                    offset = slot - start
                    data[offset: offset + 4] = self.planted(slot).to_bytes(4, "little")
            filled.append(bytes(data))
        return tuple(filled)


def fixed_cases():
    """A handle of zero, one and a negative-looking word, all ones, and a word whose high half is
    set while its low half reads nothing."""
    return (Case(0, 1), Case(1, 2), Case(0x80000000, 3), Case(MASK32, 4), Case(0x8000_0001, 5))


def random_case(rng):
    """A handle drawn from the values near zero and a seed of its own."""
    handle = rng.choice((0, 1, MASK32, 0x80000000, rng.getrandbits(32)))
    return Case(handle, rng.getrandbits(24))


def runs_free(case, mutation=None):
    """Whether that free ran for this handle."""
    if mutation == "free_not_called":
        return False
    if mutation == "free_always_called":
        return True
    return case.handle != 0


def slot_after(case, slot, mutation=None):
    """What that slot holds after the run: zero for every cleared one and its own word for a defect
    that leaves it."""
    if mutation is not None and LEFT_ALONE.get(slot) == mutation:
        return case.planted(slot)                    # a defect that leaves this word alone
    if slot == HANDLE_SLOT:
        if not runs_free(case, mutation):
            return case.handle                       # the skip path never writes it
        return MASK32 if mutation == "handle_set_to_minus_one" else 0
    if slot == BYTE_SLOT and mutation != "byte_left":
        return 0
    if slot == BYTE_SLOT:
        return case.planted(slot) & 0xFF
    return 0


def expected_windows(case, mutation=None):
    """The four windows after that run, every cleared slot at zero."""
    filled = []
    for (start, size), data in zip(WINDOWS, case.windows(), strict=True):
        window = bytearray(data)
        for slot in SLOTS:
            offset = slot - start
            if not 0 <= offset < size:
                continue
            after = slot_after(case, slot, mutation)
            if slot == BYTE_SLOT:
                # One byte of that dword and nothing beside it; a word store would take the rest too.
                window[offset] = case.planted(slot) & 0xFF if mutation == "byte_left" else 0
                if mutation == "byte_written_as_a_word":
                    window[offset + 1: offset + 4] = b"\x00\x00\x00"
                continue
            width = 4
            if mutation == "low_word_one_byte_off" and slot == WORD_LOW_ONE:
                offset += 1                          # a store one byte up leaves the first alone
            window[offset: offset + width] = after.to_bytes(width, "little")
        if mutation == "data_window_touched" and window:
            window[0] = 0x7A                         # a store into the wrong place in that window
        filled.append(bytes(window))
    return tuple(filled)


def expected_events(case, mutation=None):
    """What runs: that free with the handle it was given, unless it does not run or the slot went
    first."""
    if not runs_free(case, mutation):
        return ()
    slot = 0 if mutation == "handle_slot_written_first" else mask(case.handle)
    return (("free", mask(case.handle), slot),)


def answer_of(case):
    """What that free answers, a word of its own so a run cannot pass for an untouched register."""
    return mask(0x478A00 + (case.seed & 0xFF))


def model(case, mutation=None):
    """The observables for that handle."""
    incoming = incoming_of(case.seed)
    registers = dict(incoming)
    if mutation == "eax_left_as_it_came":
        registers["eax"] = incoming["eax"]           # a port that drops that answer keeps this one
    elif runs_free(case, mutation):
        registers["eax"] = answer_of(case)
    # ECX holds the handle on both paths: it was loaded from that slot before anything ran.
    registers["ecx"] = (0x5A5A0000 + (case.seed & 0xFFFF)) if mutation == "ecx_clobbered" \
        else mask(case.handle)
    for name in ("edx", "esi", "edi", "ebp"):
        if mutation == name + "_clobbered":
            registers[name] = 0x11000000 + (case.seed & 0xFFFF)
    if mutation == "ebx_not_restored":
        registers["ebx"] = 0
    # That window holds the harness's return word at its top, the incoming EBX below it and, on the
    # path that frees, the return address of that call under the saved one.
    stack = bytearray(pattern(STACK_DEPTH, mask(case.seed)))
    stack[STACK_DEPTH - 4: STACK_DEPTH] = emu.RET_MAGIC.to_bytes(4, "little")
    saved = STACK_DEPTH - 8
    stack[saved: saved + 4] = incoming_of(case.seed)["ebx"].to_bytes(4, "little")
    if runs_free(case, mutation):
        below = FREE_RETURNS_TO
        stack[saved - 4: saved] = below.to_bytes(4, "little")
    return {"events": expected_events(case, mutation), "windows": expected_windows(case, mutation),
            "stack": bytes(stack), "registers": registers,
            "esp": SP_INIT + (4 if mutation == "esp_off_by_four" else 0)}


MUTATIONS = ("free_not_called", "free_always_called", "handle_slot_written_first",
             "low_word_one_byte_off", "word_a48_left", "word_a4c_left", "word_cbd8_left",
             "word_cbf0_left", "word_ce30_left", "byte_left", "byte_written_as_a_word",
             "handle_set_to_minus_one", "eax_left_as_it_came", "ebx_not_restored",
             "ecx_clobbered", "edx_clobbered", "esi_clobbered", "edi_clobbered",
             "ebp_clobbered", "esp_off_by_four", "data_window_touched")


class Rig:
    """One emulator; that callee is hooked and the data windows replanted for every case."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.events = ()
        self.answer = 0
        machine.hook(FREE, lambda current: self.on_free(current), 0)

    def on_free(self, machine):
        """The handle it was given and the slot's word at that moment."""
        slot = machine.r32(HANDLE_SLOT)
        self.events += (("free", mask(machine.mu.reg_read(UC_X86_REG_ECX)), mask(slot)),)
        return self.answer

    def run(self, case):
        """Plant the windows for that handle, then call."""
        machine = self.machine
        mu = machine.mu
        self.events = ()
        self.answer = answer_of(case)
        for (start, _size), data in zip(WINDOWS, case.windows(), strict=True):
            mu.mem_write(start, data)
        self.stack_before = pattern(STACK_DEPTH, mask(case.seed))
        mu.mem_write(SP_INIT - STACK_DEPTH, self.stack_before)

        machine.call(FUNC, limit=CALL_LIMIT, regs=incoming_of(case.seed))   # EAX is read from the register below
        return {"events": self.events,
                "windows": tuple(bytes(mu.mem_read(start, size)) for start, size in WINDOWS),
                "stack": bytes(mu.mem_read(SP_INIT - STACK_DEPTH, STACK_DEPTH)),
                "registers": {name: mask(mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                              for name in REGISTERS},
                "esp": mask(mu.reg_read(UC_X86_REG_ESP))}


def describe(key, found, want):
    """One line naming the first difference of that observable."""
    if key == "registers":
        for name in want:
            if found[name] != want[name]:
                return f"{name}: got={found[name]:#x} want={want[name]:#x}"
        return "registers differ with no field naming it"
    if key == "esp":
        return f"got={found:#x} want={want:#x}"
    if key == "stack":
        length = min(len(found), len(want))
        position = next((offset for offset in range(length) if found[offset] != want[offset]), -1)
        return (f"byte {position:#x}: got={found[position]:#02x} want={want[position]:#02x}"
                if position >= 0 else f"length got={len(found)} want={len(want)}")
    for index, (found_window, want_window) in enumerate(zip(found, want, strict=True)):
        length = min(len(found_window), len(want_window))
        position = next((offset for offset in range(length)
                         if found_window[offset] != want_window[offset]), -1)
        if position >= 0:
            return (f"window {index} byte {position:#x}: got={found_window[position]:#02x} "
                    f"want={want_window[position]:#02x}")
    return "windows differ with no byte naming it"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; a message on the first difference, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        if got["events"] != want["events"]:
            return (f"case {number} FUN_{FUNC:08x} {case!r} events: got={got['events']!r} "
                    f"want={want['events']!r}")
        for key in ("windows", "stack", "registers", "esp"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} {case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        assert eip == emu.RET_MAGIC, f"case {number} did not return: eip={eip:#x}"
    return None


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

    rig = Rig(str(exe))
    difference = check(rig, arguments.seed, arguments.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    fixed = len(fixed_cases())
    print(f"ok: {max(arguments.count, fixed)} cases for FUN_{FUNC:08x} inv_mode_reset "
          f"({fixed} of them fixed)")
    if arguments.mutation_check:
        for mutation in MUTATIONS:
            difference = check(rig, arguments.seed, arguments.count, mutation)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {mutation}")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {difference[:140]}")


if __name__ == "__main__":
    main()