# SPDX-License-Identifier: GPL-3.0-or-late
"""FUN_0045b3e0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python automap_room_list_passes.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0045b3e0

`FUN_0045b3e0` (`0x45b3e0..0x45b43d`, 91 bytes) reads no argument of its own:

    PUSH EBP ; MOV EBP,ESP ; SUB ESP,0x8 ; PUSH EBX
    CALL 0x004646a0                   ; answers a pointer (plain RET)
    MOV EBX,EAX ; TEST EBX,EBX ; JZ 0x0045b436      ; no room: the epilogue
    PUSH EDI
    LEA EAX,[EBP-0x4] ; PUSH EAX     ; &count
    LEA ECX,[EBP-0x8] ; PUSH ECX     ; &other
    PUSH EBX                         ; the room
    CALL 0x00619790                  ; ret 0xc: fills the two words it is given
    XOR EDI,EDI
    CMP dword ptr [EBP-0x4],EDI ; JBE 0x0045b435    ; the count bounds the passes
    PUSH ESI
  pass:                               ; 0x0045b410, EDI from 0 to count-1
    MOV ESI,[EBX+0x74]                ; the list head, read on each pass
    JZ -> the pass step
  node:                               ; 0x0045b417, ESI one node
    CMP dword ptr [ESI],0x5 ; JNZ -> the link step
    PUSH ESI ; CALL 0x0045b1e0        ; ret 4, on the node
  link:                               ; 0x0045b422
    MOV ESI,[ESI+0xe8] ; JNZ -> the node ; else the pass step
  pass step:                          ; 0x0045b42c
    ADD EDI,1 ; CMP EDI,[EBP-0x4] ; JC -> the pass
    POP ESI ; POP EDI ; POP EBX ; MOV ESP,EBP ; POP EBP ; RET

So the pointer `0x4646a0` answers gives the list at its `+0x74` (walked by
`+0xe8`), and each of the `count` passes calls `0x45b1e0` on the nodes of that list
whose `+0` dword is 5. `ECX` on entry only matters on the no-room path; `EDX` is left as it came
in. The function stores nothing of its own: the count and the other word come from
the callee it calls, and the count is unsigned, so the cases keep it at 0..4.

The three callees are hooked: `0x4646a0` (plain `RET`) answers the case's pointer,
`0x619790` (ret 0xc) writes the case's `other` word at its second stack argument and
its `count` word at its third and answers a word, and `0x45b1e0` (ret 4) answers a
fresh per-case dword from `answer()`, which the model reads with the same visit
number. What a case shows is the hook events (name, the ESP each is entered at, the
node or the arguments), the frame band (the saved EBP, EBX, EDI and ESI, the two words
`0x619790` writes, the return addresses the CALLs push, `RET_MAGIC` at the entry
ESP), the guard bands under and above it, the room block with a guard on each side
and the case's list written in it, and `EAX`, `ECX`, `EDX`, `EBX`, `ESI`, `EDI`,
`EBP`, `ESP`, `EIP == emu.RET_MAGIC`.

The fixed cases take the room as 0 (the `JZ` arm, before `PUSH EDI`), the count as 0
(the `JBE` arm), 1, 2 and 3 with the `other` word different from it, an empty list,
nodes whose `+0` is 4, 5, 6 and 0xffffffff, a chain of four nodes, and each node's
`+4` marker set to 5 or not so the `kind_read_at_plus4` mutant has something to
read. The count and the `other` word stay in 0..4 in both the fixed and the random
cases, since every pass and every visit is an observed event. `--mutation-check`
plants one defect at a time in the model; `MUTATIONS` lists them.

`d2d` draws its own automap (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x45B3E0
ROOM, FILL, VISIT = 0x4646A0, 0x619790, 0x45B1E0
RET_ROOM, RET_FILL, RET_VISIT = 0x45B3EC, 0x45B401, 0x45B422
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4                 # RET_MAGIC at [ESP], no stack argument
EBP_AT = ENTRY_ESP - 4                  # after PUSH EBP
ESP_AFTER_RET = ENTRY_ESP + 4           # the return word popped, plain RET
ROOM_ESP, FILL_ESP, VISIT_ESP = -0x14, -0x24, -0x20   # ESP each hook sees, less ENTRY_ESP
ECX_IN, EDX_IN, EBX_IN, ESI_IN, EDI_IN = 0x1234, 0x5678, 0x2222, 0x3333, 0x4444
EBP_IN = 0x6666          # the frame's own EBP: PUSH EBP saves it, POP EBP restores it
FRAME_BASE, FRAME_SPAN = 0x20, 0x30     # the deepest word is ENTRY_ESP-0x24, the
    # band runs up to ENTRY_ESP+0x10 (the entry word and the one above it)
BELOW_SPAN, ABOVE_SPAN = 0x20, 0x20     # stack bytes watched under and above it
STACK_BASE = ENTRY_ESP - FRAME_BASE - BELOW_SPAN
STACK_SPAN = BELOW_SPAN + FRAME_SPAN + ABOVE_SPAN
GUARD = 0x40                            # bytes on each side nothing may touch
NODE, LIST_HEAD = 0x100, 0x74           # bytes per block, the list head in the room
KIND, MARKER, LINK = 0x0, 0x4, 0xE8     # the node's fields (the walk reads +0/+0xe8)
MAX_NODES = 4                           # the fixed cases list four nodes
MAX_PASSES = 8                           # the count and the other word stay in 0..4
OBJ_SIZE = NODE * (1 + MAX_NODES)
WORD = 0xFFFFFFFF
CALL_LIMIT = 100000


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def put(data, offset, value, width=4):
    """One little-endian dword at offset of an image."""
    data[offset:offset + width] = struct.pack('<I', value & WORD)


def node_at(base, index):
    return base + NODE * (index + 1)


def room_image(base, case):
    """The pointer block as the case sets it up: the pattern with the list written in
    it (the head at +0x74, the links at +0xe8). Nothing the function does changes it.
    """
    (_count, _other, room, nodes, seed) = case
    data = bytearray(pattern(2 * GUARD + OBJ_SIZE, seed & 0x7F))

    def slot(address):
        return GUARD + address - base

    put(data, slot(base) + LIST_HEAD, node_at(base, 0) if room and nodes else 0)
    for index, (kind, marker) in enumerate(nodes):
        node = slot(node_at(base, index))
        put(data, node + KIND, kind)
        put(data, node + MARKER, marker)
        put(data, node + LINK,
            node_at(base, index + 1) if index + 1 < len(nodes) else 0)
    return bytes(data)


def answer(case, index):
    """A fresh per-case dword for one callee: mixed from the case's seed and the call
    number, so the model and the hooks read the same word without a log."""
    seed = case[4]
    return (seed * 0x9E3779B1 + index * 0xC2B2AE35 + 0x13579BDF) & WORD


def fill_words(case, mutation=None):
    """The two dwords 0x619790 writes: `other` at [ebp-0x8] and the count at
    [ebp-0x4], the count bounding the passes."""
    count, other = case[0], case[1]
    if mutation == "fill_args_swapped":
        count, other = other, count
    return count, other


def passes_of(case, mutation=None):
    """How many passes run: the count 0x619790 wrote at [ebp-0x4], read unsigned, and
    only once the room is not 0 (the PUSH ESI at 0x45b408 goes with it)."""
    if not case[2]:
        return 0
    passes = {"count_zero_forced": 0, "count_always_one": 1}.get(mutation,
                                                                 fill_words(case, mutation)[0])
    if mutation == "passes_off_by_one":
        passes = max(0, passes - 1)
    if mutation == "walk_not_done":
        passes = min(passes, 1)
    if passes > MAX_PASSES:
        raise ValueError(f"pass count {passes} outside the 0..{MAX_PASSES} the cases use")
    return passes


def walk(case, mutation=None):
    """The nodes 0x45b1e0 runs on, in order: the list at the room's +0x74 walked by
    +0xe8, once per pass, each node whose +0 dword is 5."""
    nodes = case[3]
    visited = []
    for _pass in range(passes_of(case, mutation)):
        chain = range(len(nodes))
        if mutation == "link_not_followed":
            chain = chain[:1]
        for index in chain:
            kind, marker = nodes[index]
            if mutation == "visit_call_dropped":
                continue
            if mutation == "kind_test_inverted":
                if kind != 5:
                    visited.append(index)
            elif mutation == "kind_read_at_plus4":
                if marker == 5:
                    visited.append(index)
            elif kind == 5:
                visited.append(index)
    return visited


class Rig:
    """One emulator; each case refills the room block and the stack region."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.base = self.machine.alloc(OBJ_SIZE + 2 * GUARD) + GUARD
        self.events = None
        self.case = None
        self.visits = 0
        for address, handler, words in ((ROOM, self.on_room, 0), (FILL, self.on_fill, 3),
                                        (VISIT, self.on_visit, 1)):
            self.machine.hook(address, handler, words)

    def esp(self):
        return self.machine.mu.reg_read(UC_X86_REG_ESP)

    def on_room(self, e):
        """0x4646a0: answers the case's pointer (0 on the no-pointer cases)."""
        value = self.case[2]
        self.events.append(("room", self.esp() - ENTRY_ESP, value))
        return value

    def on_fill(self, e):
        """0x619790: writes the case's `other` word and its count through the two
        pointers it is given, and answers a word."""
        machine = self.machine
        first, second = machine.arg(1), machine.arg(2)
        machine.w32(first, self.case[1])
        machine.w32(second, self.case[0])
        self.events.append(("fill", self.esp() - ENTRY_ESP, first - ENTRY_ESP,
                            second - ENTRY_ESP, self.case[1], self.case[0]))
        return answer(self.case, 0)

    def on_visit(self, e):
        """0x45b1e0 on one node: answers a fresh per-case dword."""
        node = self.machine.arg(0)
        value = answer(self.case, self.visits + 1)
        self.visits += 1
        self.events.append(("visit", self.esp() - ENTRY_ESP, node - self.base, value))
        return value

    def run(self, case):
        """(count, other, room, nodes, seed): fill the memory, call the function,
        return what it did and left behind."""
        machine = self.machine
        mu = machine.mu
        self.case, self.events, self.visits = case, [], 0
        mu.mem_write(self.base - GUARD, room_image(self.base, case))
        mu.mem_write(STACK_BASE, pattern(STACK_SPAN, (case[4] + 1) & 0x7F))
        machine.call(ADDR, ecx=ECX_IN, edx=EDX_IN, limit=CALL_LIMIT,
                     regs={"ebx": EBX_IN, "esi": ESI_IN, "edi": EDI_IN, "ebp": EBP_IN})
        return {
            "events": list(self.events),
            "stack": bytes(machine.read(STACK_BASE, STACK_SPAN)),
            "room": bytes(machine.read(self.base - GUARD, 2 * GUARD + OBJ_SIZE)),
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "edi": mu.reg_read(UC_X86_REG_EDI),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


def stack_image(case, mutation=None):
    """The stack band the function leaves: the pattern with the words it writes, in
    the order the disassembly writes them (the caller's RET_MAGIC at the entry ESP,
    the saved EBP and EBX, then on the room path the room CALL's return word, the
    saved EDI, the three fill arguments and the fill's return word, the count and the
    other word the callee writes, the saved ESI and one PUSH ESI plus a return word
    per visit)."""
    (count, other, room, nodes, seed) = case
    data = bytearray(pattern(STACK_SPAN, (seed + 1) & 0x7F))

    def at(address):
        return address - STACK_BASE

    writes = [(ENTRY_ESP, emu.RET_MAGIC), (EBP_AT, EBP_IN), (EBP_AT - 0xc, EBX_IN),
              (EBP_AT - 0x10, RET_ROOM)]     # the room CALL runs before the JZ
    if room:
        count_word, other_word = fill_words(case, mutation)
        writes += [(EBP_AT - 0x10, EDI_IN), (EBP_AT - 0x14, EBP_AT - 0x4),
                   (EBP_AT - 0x18, EBP_AT - 0x8), (EBP_AT - 0x1c, room),
                   (EBP_AT - 0x20, RET_FILL),
                   (EBP_AT - 0x4, count_word), (EBP_AT - 0x8, other_word)]
        if passes_of(case, mutation):
            writes.append((EBP_AT - 0x14, ESI_IN))
        for index in walk(case, mutation):
            writes += [(EBP_AT - 0x18, node_at(case[2], index)),
                       (EBP_AT - 0x1c, RET_VISIT)]
    drops = {"saved_ebx_dropped": EBP_AT - 0xc, "saved_edi_dropped": EBP_AT - 0x10,
             "saved_esi_dropped": EBP_AT - 0x14, "count_word_dropped": EBP_AT - 0x4,
             "other_word_dropped": EBP_AT - 0x8}
    if mutation in drops:
        writes = [w for w in writes if w[0] != drops[mutation]]
    if mutation == "below_guard_written":
        put(data, BELOW_SPAN // 2, 0)
    elif mutation == "above_guard_written":
        put(data, BELOW_SPAN + FRAME_SPAN + ABOVE_SPAN // 2, 0)
    for offset, value in writes:
        put(data, at(offset), value)
    return bytes(data)


def room_image_after(base, case, mutation=None):
    """The pointer block after the call: the image the case set up, since the function
    stores nothing in it. The two mutants claim a write it does not make."""
    data = bytearray(room_image(base, case))
    if mutation == "room_guard_written":
        put(data, GUARD // 2, 0)
    elif mutation == "room_word_written":
        put(data, GUARD + LIST_HEAD, 0)
    return bytes(data)


def events_model(case, base, mutation=None):
    """The hook events: the room call, then on the room path the fill on the two
    frame slots, then one 0x45b1e0 call per pass over the list at the room's +0x74
    for each node whose +0 dword is 5."""
    (count, other, room, _nodes, _seed) = case
    events = [("room", ROOM_ESP + (4 if mutation == "room_esp_off_by_four" else 0), room)]
    if not room:
        return events, ECX_IN, 0
    count_word, other_word = fill_words(case, mutation)
    events.append(("fill", FILL_ESP + (4 if mutation == "fill_esp_off_by_four" else 0),
                   (EBP_AT - 0x8) - ENTRY_ESP, (EBP_AT - 0x4) - ENTRY_ESP,
                   other_word, count_word))
    if mutation == "fill_event_dropped":
        events = events[:1]
    eax = 0 if mutation == "fill_answer_is_zero" else answer(case, 0)
    ecx = EBP_AT - 0x8                 # LEA ECX,[EBP-0x8] before the fill call
    if mutation == "ecx_is_incoming":
        ecx = ECX_IN
    for position, index in enumerate(walk(case, mutation)):
        value = 0 if mutation == "visit_answer_is_zero" else answer(case, position + 1)
        events.append(("visit", VISIT_ESP + (4 if mutation == "visit_esp_off_by_four" else 0),
                       NODE * (index + 1), value))
        eax = value
    return events, ecx, eax


def model(case, base, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    events, ecx, eax = events_model(case, base, mutation)
    if mutation == "eax_is_zero":
        eax = 0
    kept = {"ebx": EBX_IN, "esi": ESI_IN, "edi": EDI_IN, "ebp": EBP_IN}
    for name, mutant in (("ebx", "ebx_not_kept"), ("esi", "esi_not_kept"),
                         ("edi", "edi_not_kept"), ("ebp", "ebp_not_restored")):
        if mutation == mutant:
            kept[name] = 0
    return dict({"events": events, "stack": stack_image(case, mutation),
                 "room": room_image_after(base, case, mutation), "eax": eax, "ecx": ecx,
                 "edx": 0 if mutation == "edx_clobbered" else EDX_IN,
                 "esp": ESP_AFTER_RET + (4 if mutation == "esp_off_by_four" else 0)},
                **kept)


MUTATIONS = ("count_zero_forced", "count_always_one", "passes_off_by_one", "walk_not_done",
             "link_not_followed", "kind_test_inverted", "kind_read_at_plus4",
             "visit_call_dropped", "room_esp_off_by_four", "fill_esp_off_by_four",
             "visit_esp_off_by_four", "fill_args_swapped", "fill_event_dropped",
             "fill_answer_is_zero", "visit_answer_is_zero", "saved_ebx_dropped",
             "saved_edi_dropped", "saved_esi_dropped", "count_word_dropped",
             "other_word_dropped", "below_guard_written", "above_guard_written",
             "room_guard_written", "room_word_written", "eax_is_zero", "ecx_is_incoming",
             "edx_clobbered", "esp_off_by_four", "ebx_not_kept", "esi_not_kept",
             "edi_not_kept", "ebp_not_restored")
OBSERVABLES = ("events", "stack", "room", "eax", "ecx", "edx", "ebx", "esi", "edi",
               "ebp", "esp")


def describe(key, got, want):
    if key in ("stack", "room"):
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


def fixed_cases(rig):
    """The room as 0 (the JZ arm, before PUSH EDI), the count as 0 (the JBE arm), 1,
    2 and 3 with the `other` word different from it, an empty list, nodes whose +0 is
    4, 5, 6 and 0xffffffff, a chain of four nodes, and the +4 markers set so the
    plus-4 read mutant has something to read. The count and the `other` word both
    stay in 0..4: the passes are observed one by one, and the swapped-argument
    mutant reads the `other` word as the count."""
    room = rig.base
    return [
        (0, 0, 0, ((5, 5), (4, 4)), 1),                    # no room: JZ arm
        (0, 1, room, ((5, 5), (4, 4)), 2),                 # count 0: JBE arm
        (1, 0, room, (), 3),                               # empty list
        (2, 1, room, ((4, 4), (5, 4), (6, 6), (0xFFFFFFFF, 5)), 4),
        (3, 2, room, ((5, 4), (5, 5), (4, 5), (5, 4)), 5),  # four-node chain
        (1, 3, room, ((5, 5),), 6),
    ]


def random_case(rng, rig):
    """A count and an `other` word in 0..4, and a list of 0..4 nodes whose +0 is 5
    four times in five, so the visit path is the common one."""
    count = rng.randrange(5)
    nodes = tuple((5 if rng.randrange(5) else rng.choice((0, 4, 6, 0xFFFFFFFF)),
                   5 if rng.randrange(2) else rng.randrange(4))
                  for _ in range(rng.randrange(5)))
    room = 0 if rng.randrange(10) == 0 else rig.base
    return (count, rng.randrange(5), room, nodes, rng.getrandbits(8))


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference
    between the run and the model, else None."""
    rng = random.Random(seed)
    fixed = fixed_cases(rig)
    cases = [*fixed, *(random_case(rng, rig) for _ in range(max(0, count - len(fixed))))]
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, rig.base, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case[:3]!r} {key}: "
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
    ran = max(args.count, len(fixed_cases(rig)))
    print(f"ok: {ran} cases for FUN_{ADDR:08x} automap_room_list_passes")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{ADDR:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
