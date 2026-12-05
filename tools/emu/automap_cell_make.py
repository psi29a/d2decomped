# SPDX-License-Identifier: GPL-3.0-or-late
"""FUN_00457e40 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python automap_cell_make.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00457e40

`FUN_00457e40` (`0x457e40..0x457e72`, 51 bytes, 18 instructions) fills one automap
cell and hands it to the tree insert:

    PUSH EBP ; MOV EBP,ESP
    CALL 0x00457c30                    ; a cell of the chunk pool (automap.md)
    MOV ECX,[EBP+0x18] ; MOV DX,[EBP+0x8]  ; MOV [EAX],ECX
    MOV CX,[EBP+0xc]       ; MOV [EAX+4],DX
    MOV DX,[EBP+0x10]      ; MOV [EAX+6],CX ; MOV [EAX+8],DX
    MOV EDX,[EBP+0x14]     ; MOV ECX,EAX
    CALL 0x00457b00                    ; ECX the cell, EDX the tree slot
    POP EBP ; RET 0x14                 ; five stack words, cleaned by this function

The five stack arguments (cleaned by this function, `ret 0x14`) are read through the `EBP` frame: the word at `[EBP + 0x18]` goes in as the dword
at `[cell + 0]`, the word at `[EBP + 0x8]` as the word at `[cell + 4]`, the one at
`[EBP + 0xc]` as the word at `[cell + 6]` and the one at `[EBP + 0x10]` as the word
at `[cell + 8]` - the layout automap.md gives for a cell (+0 the saved flag, then
the cel, x and y words). The fourth argument, `[EBP + 0x14]` (the tree selector, a full dword),
is not stored: it becomes `EDX` for `FUN_00457b00`, which takes `ECX` the cell;
the fifth, `[EBP + 0x18]`, is the saved flag. `EAX` at the return is the
insert's answer.

Both callees are hooked (each is a plain `RET`, so no stack word is popped) and
answer a fresh per-case value: `FUN_00457c30` answers the cell pointer, a random
slot of a watched block preset with a pattern that has no zero byte, and
`FUN_00457b00` answers a random dword. The observables of a case are the hook
events (each callee's return word, its `ECX`/`EDX` and the `ESP` it is entered
at, and for the insert the flag, cel, x and y the cell holds when the insert is
entered, since the real insert orders cells by x), that whole block, the stack region around the frame, and `EAX`, `ECX`, `EDX`,
`ESI`, `ESP`, `EIP == emu.RET_MAGIC`.

The fixed cases put the three cell words at 0, 1, 0xffff, 0x8000 and 0x80000000,
so a word store is seen with its high half set, and the two dwords at 0, 1,
0x7fffffff, 0x80000000 and 0xffffffff. `--mutation-check` plants one defect at a
time in the model, and `mutations()` lists them.

`d2d` builds its automap cells in C++ (`components/rules/ui/automap_cells.hpp`),
not compared here.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x457E40
ALLOC, INSERT = 0x457C30, 0x457B00     # the cell's allocator, then the tree insert
ALLOC_SITE, INSERT_SITE = 0x457E48, 0x457E6F     # the addresses their CALLs push
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000    # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 24                   # RET_MAGIC plus the five stack words
HOOK_ESP = ENTRY_ESP - 8                   # PUSH EBP plus the CALL's word
ESP_AFTER_RET = ENTRY_ESP + 0x18           # the return word plus RET 0x14
WORD = 0xFFFFFFFF
CELL_SIZE = 0x14                          # a cell's fields run to +0x10
BLOCK = 0x400                             # the watched block the cell lands in
CELL_MIN = 0x80                           # the first slot a cell may take
SLOTS = 8                                 # the last one is CELL_MIN + 16 * (SLOTS - 1)
BELOW, ABOVE = 0x40, 0x40                 # stack bytes watched under and above
FRAME = BELOW + 24 + ABOVE
OFF_SAVED, OFF_SITE = BELOW - 4, BELOW - 8        # PUSH EBP, then the CALL's word,
    # the two CALLs sharing that slot, so the insert's return word is what is left
OFF_RET = BELOW                               # RET_MAGIC, the word at [ESP] on entry
CALL_LIMIT = 100000


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def put(data, offset, value, width=4):
    """One little-endian word (width 2) or dword (width 4) at offset of an image."""
    data[offset:offset + width] = struct.pack('<I' if width == 4 else '<H', value & (WORD if width == 4 else 0xFFFF))


class Rig:
    """One emulator; each case refills the watched block and the stack region."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.block = self.machine.alloc(BLOCK)
        self.events = None
        self.cell = None
        self.answer = None
        self.machine.hook(ALLOC, self.on_alloc, 0)
        self.machine.hook(INSERT, self.on_insert, 0)

    def esp(self):
        return self.machine.mu.reg_read(UC_X86_REG_ESP)

    def on_alloc(self, e):
        self.events.append(("alloc", e.r32(self.esp()), self.esp() - ENTRY_ESP))
        return self.cell

    def on_insert(self, e):
        mu = self.machine.mu
        cell = mu.reg_read(UC_X86_REG_ECX)
        seen = (self.machine.r32(cell), self.machine.r16(cell + 4),
                self.machine.r16(cell + 6), self.machine.r16(cell + 8))
        self.events.append(("insert", e.r32(self.esp()), cell,
                            mu.reg_read(UC_X86_REG_EDX), self.esp() - ENTRY_ESP, seen))
        return self.answer

    def run(self, case):
        """(cel word, x word, y word, tree slot, flag, slot index, answer, seed):
        fill the block and the stack region, call the function, return what it did."""
        (cel, x, y, tree, flag, slot, answer, seed) = case
        machine = self.machine
        mu = machine.mu
        self.events, self.answer = [], answer
        self.cell = self.block + CELL_MIN + 16 * slot
        machine.mu.mem_write(self.block, pattern(BLOCK, seed & 0x7F))
        machine.mu.mem_write(ENTRY_ESP - BELOW, pattern(FRAME, (seed + 1) & 0x7F))
        machine.call(ADDR, cel, x, y, tree, flag, limit=CALL_LIMIT)
        return {
            "events": list(self.events),
            "block": bytes(machine.read(self.block, BLOCK)),
            "frame": bytes(machine.read(ENTRY_ESP - BELOW, FRAME)),
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


DROPPED = {"cell_flag_dropped": 0, "cell_cel_dropped": 1,
           "cell_x_dropped": 2, "cell_y_dropped": 3}


def cell_image(rig, case, mutation=None):
    """The watched block as the call should leave it: the pattern with the cell's
    five bytes written at its slot."""
    (cel, x, y, tree, flag, slot, answer, seed) = case
    data = bytearray(pattern(BLOCK, seed & 0x7F))
    base = CELL_MIN + 16 * slot
    writes = [(0, flag, 4), (4, cel, 2), (6, x, 2), (8, y, 2)]
    if mutation in DROPPED:
        writes = [w for i, w in enumerate(writes) if i != DROPPED[mutation]]
    if mutation == "cell_cel_is_dword":
        writes = [writes[0], (4, cel, 4), writes[3]]   # a dword store also covers +6
    elif mutation == "cell_words_swapped":
        writes[1], writes[2] = (4, x, 2), (6, cel, 2)
    elif mutation == "cell_y_off_by_two":
        writes[3] = (6, y, 2)
    elif mutation == "cell_flag_is_word":
        writes[0] = (0, flag, 2)
    if mutation == "cell_zeroed":
        for i in range(CELL_SIZE):
            data[base + i] = 0
    for offset, value, width in writes:
        put(data, base + offset, value, width)
    if mutation == "cell_past_end_written":
        put(data, base + CELL_SIZE, 0)
    return bytes(data)


def frame_image(rig, case, mutation=None):
    """The stack region as the call should leave it: the pattern with the five
    arguments, the return word, the saved EBP and the allocator's return word."""
    (cel, x, y, tree, flag, slot, answer, seed) = case
    data = bytearray(pattern(FRAME, (seed + 1) & 0x7F))
    writes = [(OFF_SAVED, 0), (OFF_SITE, INSERT_SITE), (OFF_RET, emu.RET_MAGIC)]
    writes += [(BELOW + 4 + 4 * i, value) for i, value in enumerate((cel, x, y, tree, flag))]
    if mutation == "saved_ebp_dropped":
        writes = [w for w in writes if w[0] != OFF_SAVED]
    elif mutation == "call_word_dropped":
        writes = [w for w in writes if w[0] != OFF_SITE]
    elif mutation == "frame_word_written":
        writes.append((BELOW - 0x20, 0))
    for offset, value in writes:
        put(data, offset, value)
    return bytes(data)


def events_model(rig, case, mutation=None):
    """The hook events: the allocator, then the insert with the cell and the tree
    word, each entered HOOK_ESP bytes under the frame."""
    (cel, x, y, tree, flag, slot, answer, seed) = case
    cell = rig.block + CELL_MIN + 16 * slot
    events = []
    old = pattern(BLOCK, seed & 0x7F)[CELL_MIN + 16 * slot:][:10]     # what the allocator left
    stale = (struct.unpack_from("<I", old, 0)[0], *struct.unpack_from("<3H", old, 4))
    if mutation != "alloc_event_dropped":
        site = ALLOC_SITE + 4 if mutation == "alloc_site_wrong" else ALLOC_SITE
        delta = HOOK_ESP - ENTRY_ESP + (4 if mutation == "alloc_esp_off_by_four" else 0)
        events.append(("alloc", site, delta))
    if mutation != "insert_event_dropped":
        cell_arg, tree_arg = cell, tree
        if mutation == "insert_cell_arg_zero":
            cell_arg = 0
        elif mutation == "insert_tree_arg_zero":
            tree_arg = 0
        elif mutation == "insert_args_swapped":
            cell_arg, tree_arg = tree, cell
        site = INSERT_SITE + 4 if mutation == "insert_site_wrong" else INSERT_SITE
        delta = HOOK_ESP - ENTRY_ESP + (4 if mutation == "insert_esp_off_by_four" else 0)
        seen = (flag & WORD, cel & 0xFFFF, x & 0xFFFF, y & 0xFFFF)
        if mutation == "insert_sees_stale_x":              # bug: x written after the insert
            seen = (seen[0], seen[1], stale[2], seen[3])
        elif mutation == "insert_sees_stale_cell":         # bug: the cell filled after the insert
            seen = stale
        events.append(("insert", site, cell_arg, tree_arg, delta, seen))
    return events


WORD_TRIPLES = ((0xFFFF, 0x8000, 1), (0, 0, 0), (1, 0xFFFF, 0x80000000),
                (0x80000000, 0x8000, 0xFFFF), (0x1234, 0x5678, 0x9ABC))
DWORD_PAIRS = ((0, 0), (WORD, 1), (0x80000000, 0x7FFFFFFF), (0x12345678, 0x9ABCDEF0))


def fixed_cases():
    """The three cell words at 0, 1, 0xffff, 0x8000 and 0x80000000 (so a word
    store is seen with its high half set) with the tree word and the flag at 0, 1,
    0x7fffffff, 0x80000000 and 0xffffffff."""
    return [(cel, x, y, tree, flag, index % SLOTS, 0x5150000 + index, index)
            for index, (cel, x, y) in enumerate(WORD_TRIPLES)
            for tree, flag in ((tree, flag) for tree, flag in DWORD_PAIRS)]


def random_case(rng):
    """Random stack words and dwords, small words four times in five, and a random
    slot of the watched block."""
    word = lambda: rng.getrandbits(16) if rng.randrange(4) else rng.getrandbits(32)
    return (word(), word(), word(), rng.getrandbits(32), rng.getrandbits(32),
            rng.randrange(SLOTS), rng.getrandbits(32), rng.getrandbits(8))


def registers(rig, case, mutation=None):
    """(eax, ecx, edx, esi, esp) the call should leave: the insert's answer, the
    cell, the tree word, and the frame's ESP."""
    (cel, x, y, tree, flag, slot, answer, seed) = case
    cell = rig.block + CELL_MIN + 16 * slot
    eax = {"eax_is_cell": cell, "eax_is_zero": 0}.get(mutation, answer)
    ecx = 0 if mutation == "ecx_is_zero" else cell
    edx = flag if mutation == "edx_is_flag" else tree
    esp = ESP_AFTER_RET + (4 if mutation == "esp_off_by_four" else 0)
    return eax, ecx, edx, 0, esp


def model(rig, case, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    eax, ecx, edx, esi, esp = registers(rig, case, mutation)
    return {"events": events_model(rig, case, mutation),
            "block": cell_image(rig, case, mutation),
            "frame": frame_image(rig, case, mutation), "eax": eax, "ecx": ecx,
            "edx": edx, "esi": esi, "esp": esp, "eip": emu.RET_MAGIC}


MUTATIONS = ("cell_flag_dropped", "cell_cel_dropped", "cell_x_dropped", "cell_y_dropped",
             "cell_words_swapped", "cell_y_off_by_two", "cell_cel_is_dword",
             "cell_flag_is_word", "cell_zeroed", "cell_past_end_written",
             "alloc_event_dropped", "alloc_site_wrong", "alloc_esp_off_by_four",
             "insert_sees_stale_x", "insert_sees_stale_cell",
             "insert_event_dropped", "insert_site_wrong", "insert_esp_off_by_four",
             "insert_cell_arg_zero", "insert_tree_arg_zero", "insert_args_swapped",
             "saved_ebp_dropped", "call_word_dropped", "frame_word_written",
             "eax_is_cell", "eax_is_zero", "ecx_is_zero", "edx_is_flag", "esp_off_by_four")
OBSERVABLES = ("events", "block", "frame", "eax", "ecx", "edx", "esi", "esp")


def describe(key, got, want):
    if key in ("block", "frame"):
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
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{ADDR:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{ADDR:08x} left esp={got['esp']:08x} "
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
    print(f"ok: {rig.cases_run} cases for FUN_{ADDR:08x} automap_cell_make")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{ADDR:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
