# SPDX-License-Identifier: GPL-3.0-or-late
"""FUN_00458cd0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python automap_layer_switch.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00458cd0

`FUN_00458cd0` (`0x458cd0..0x458ceb`, 30 bytes, 9 instructions) switches the
automap's current layer map:

    PUSH EBP ; MOV EBP,ESP
    CALL 0x004584c0                ; the layer's save (automap.md, "Writing")
    CALL 0x00458680                ; its four trees freed ("When")
    MOV EAX,[EBP+0x8]              ; the one stack word: the new layer's map
    MOV [0x007a5164],EAX
    CALL 0x00458750                ; the new layer's load ("Reading")
    POP EBP ; RET 0x4              ; one stack word, cleaned by this function

The two callees before the store still run on the map `DAT_007a5164` held on
entry (they read that dword themselves), the store takes the stack word as it is,
and the load runs on the new map. `EAX` at the return is `FUN_00458750`'s answer.

The three callees are hooked (each is a plain `RET`, so no stack word is popped)
and answer a distinct per-case dword; each hook also records `DAT_007a5164` as it is
entered, which is what shows the store between the free and the load, and each
reads the return word its CALL pushed from the emulated stack. The three answers
of a case are distinct dwords and `EAX` must be the load's. The
observables of a case are the hook events (each callee's return word, the `ESP`
it is entered at and that dword), the block holding `DAT_007a5164` with a guard on
each side and it preset, the stack region around the frame, and `EAX`, `ECX`,
`EDX`, `ESI`, `ESP`, `EIP == emu.RET_MAGIC`.

The fixed cases put the map at 0, 1, 0x7fffffff, 0x80000000 and 0xffffffff on both
sides of the store. `--mutation-check` plants one defect at a time in the model,
and `mutations()` lists them.

`d2d` keeps the automap layers in its own settings (not compared).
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
ADDR = 0x458CD0
SAVE, FREE, LOAD = 0x4584C0, 0x458680, 0x458750   # the save, the free, the load
SITES = (0x458CD8, 0x458CDD, 0x458CEA)            # the addresses their CALLs push
GLOBAL = 0x7A5164                                 # the current layer's map
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 8                   # RET_MAGIC plus the one stack word
HOOK_ESP = ENTRY_ESP - 8                   # PUSH EBP plus the CALL's word
ESP_AFTER_RET = ENTRY_ESP + 8               # the return word plus RET 0x4
GUARD = 0x40                                  # bytes on each side nothing may touch
LOW = GLOBAL - GUARD
BLOCK = GUARD + 4 + GUARD
BELOW, ABOVE = 0x40, 0x40                 # stack bytes watched under and above
FRAME = BELOW + 8 + ABOVE
OFF_SAVED, OFF_SITE = BELOW - 4, BELOW - 8        # PUSH EBP, then the CALL's word,
    # the three CALLs sharing that slot, so the load's return word is what is left
OFF_RET = BELOW                               # RET_MAGIC, the word at [ESP] on entry
OFF_ARG = BELOW + 4                           # the stack word
WORD = 0xFFFFFFFF
CALL_LIMIT = 100000
MAPS = (0, 1, 0x7FFFFFFF, 0x80000000, WORD)


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def put(data, offset, value, width=4):
    """One little-endian word (width 2) or dword (width 4) at offset of an image."""
    data[offset:offset + width] = struct.pack('<I' if width == 4 else '<H',
                                              value & (WORD if width == 4 else 0xFFFF))


def answers(case):
    """The save, free and load answers of a case: three distinct dwords, so a
    function that returns an earlier callee's answer shows in EAX."""
    answer = case[2]
    return tuple((answer + 0x01010101 * (index + 1)) & WORD for index in range(3))


class Rig:
    """One emulator; each case refills the globals block and the stack region."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = None
        self.answer = None
        for address, handler in ((SAVE, self.on_save), (FREE, self.on_free), (LOAD, self.on_load)):
            self.machine.hook(address, handler, 0)

    def esp(self):
        return self.machine.mu.reg_read(UC_X86_REG_ESP)

    def event(self, name, index):
        """A hook event: the callee, its return word read from the emulated stack
        (the CALL's), the ESP it is entered at and the map dword as it stands."""
        self.events.append((name, self.machine.r32(self.esp()), self.esp() - ENTRY_ESP,
                            self.machine.r32(GLOBAL)))
        return self.answer[index]

    def on_save(self, e):
        return self.event("save", 0)

    def on_free(self, e):
        return self.event("free", 1)

    def on_load(self, e):
        return self.event("load", 2)

    def run(self, case):
        """(map_in, preset, answer, seed): fill the globals and the stack region,
        call the function, return what it did and left."""
        (map_in, preset, answer, seed) = case
        machine = self.machine
        mu = machine.mu
        self.events, self.answer = [], answers(case)
        machine.mu.mem_write(LOW, pattern(BLOCK, seed & 0x7F))
        machine.w32(GLOBAL, preset)
        machine.mu.mem_write(ENTRY_ESP - BELOW, pattern(FRAME, (seed + 1) & 0x7F))
        machine.call(ADDR, map_in, limit=CALL_LIMIT)
        return {
            "events": list(self.events),
            "globals": bytes(machine.read(LOW, BLOCK)),
            "frame": bytes(machine.read(ENTRY_ESP - BELOW, FRAME)),
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


def globals_image(case, mutation=None):
    """The globals block as the call should leave it: the pattern with the stack
    word stored at DAT_007a5164."""
    (map_in, preset, answer, seed) = case
    data = bytearray(pattern(BLOCK, seed & 0x7F))
    held = {"store_dropped": preset, "store_value_is_zero": 0}.get(mutation, map_in)
    index = GUARD + (4 if mutation == "store_off_by_four" else 0)
    put(data, index, held, 2 if mutation == "store_is_word" else 4)
    if mutation == "guard_written":
        put(data, GUARD // 2, 0)
    return bytes(data)


def frame_image(case, mutation=None):
    """The stack region as the call should leave it: the pattern with the stack
    word, the return word, the saved EBP and the load's return word."""
    (map_in, preset, answer, seed) = case
    data = bytearray(pattern(FRAME, (seed + 1) & 0x7F))
    writes = [(OFF_SAVED, 0), (OFF_SITE, SITES[2]), (OFF_RET, emu.RET_MAGIC), (OFF_ARG, map_in)]
    if mutation == "saved_ebp_dropped":
        writes = [w for w in writes if w[0] != OFF_SAVED]
    elif mutation == "call_word_dropped":
        writes = [w for w in writes if w[0] != OFF_SITE]
    elif mutation == "frame_word_written":
        writes.append((BELOW - 0x20, 0))
    for offset, value in writes:
        put(data, offset, value)
    return bytes(data)


def events_model(case, mutation=None):
    """The hook events: the save and the free on the map held on entry, then the
    store, then the load on the new map; each entered HOOK_ESP bytes under the frame."""
    (map_in, preset, answer, seed) = case
    before = map_in if mutation == "store_before_save" else preset
    after = preset if mutation == "store_after_load" else map_in
    order = (("free", SITES[1]), ("save", SITES[0])) if mutation == "events_swapped" \
        else (("save", SITES[0]), ("free", SITES[1]))
    events = []
    for name, site in order:
        if mutation == name + "_event_dropped":
            continue
        if mutation == "save_site_wrong" and name == "save":
            site += 4
        events.append((name, site, HOOK_ESP - ENTRY_ESP, before))
    if mutation != "load_event_dropped":
        events.append(("load", SITES[2], HOOK_ESP - ENTRY_ESP, after))
    return events


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    (map_in, preset, answer, seed) = case
    save_answer, free_answer, load_answer = answers(case)
    eax = {"eax_is_zero": 0, "eax_is_map": map_in, "eax_is_free_answer": free_answer,
           "eax_is_save_answer": save_answer}.get(mutation, load_answer)
    esp = ESP_AFTER_RET + (4 if mutation == "esp_off_by_four" else 0)
    return {"events": events_model(case, mutation), "globals": globals_image(case, mutation),
            "frame": frame_image(case, mutation), "eax": eax, "ecx": 0, "edx": 0,
            "esi": 0, "esp": esp, "eip": emu.RET_MAGIC}


MUTATIONS = ("store_dropped", "store_off_by_four", "store_is_word", "store_value_is_zero",
             "guard_written", "store_before_save", "store_after_load", "events_swapped",
             "save_event_dropped", "free_event_dropped", "load_event_dropped", "save_site_wrong",
             "saved_ebp_dropped", "call_word_dropped", "frame_word_written", "esp_off_by_four",
             "eax_is_zero", "eax_is_map", "eax_is_free_answer", "eax_is_save_answer")
OBSERVABLES = ("events", "globals", "frame", "eax", "ecx", "edx", "esi", "esp")


def describe(key, got, want):
    if key in ("globals", "frame"):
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


def fixed_cases():
    """The map and the map held on entry at 0, 1, 0x7fffffff, 0x80000000 and
    0xffffffff on both sides of the store, plus the pairs that are equal."""
    pairs = [(map_in, held) for map_in in MAPS for held in MAPS if map_in != held]
    pairs += [(0, 0), (WORD, WORD), (0x80000000, 0x80000000)]
    return [(map_in, held, 0x5150000 + index, index)
            for index, (map_in, held) in enumerate(pairs)]


def random_case(rng):
    """A random map, a random map held on entry (equal one time in five) and a
    random answer."""
    map_in = rng.choice(MAPS) if rng.randrange(3) else rng.getrandbits(32)
    held = map_in if rng.randrange(5) else rng.getrandbits(32)
    return (map_in, held, rng.getrandbits(32), rng.getrandbits(8))


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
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
    print(f"ok: {rig.cases_run} cases for FUN_{ADDR:08x} automap_layer_switch")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{ADDR:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
