# SPDX-License-Identifier: GPL-3.0-or-later
r"""FUN_00610b30 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python stpl_list_ctor_b.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00610b30

`FUN_00610b30` (`stpl_list_ctor_b` per unnamed-frontier.md; 0x610b30..0x610bda,
0xab bytes, the object in **ECX**, a bare `RET`, the answer **EAX** = the
object; its one call site is `d2d_ignorelist_ctor` at 0x611200):

    PUSH EBP ; MOV EBP,ESP ; PUSH ECX ; PUSH EBX ; PUSH ESI ; PUSH EDI
    EDI = ECX ; [EDI] = 0x6e62c8                    ; the vtable
    ESI = EDI+4                                    ; the list node
    [ESI+8] = 0 ; EAX = ESI+4 ; [EAX] = EAX        ; [this+8] points at itself
    [ESI] = 0xdddddddd                             ; the not-ready mark
    EBX = EDI+0x14 ; NOT EAX ; [ESI+8] = EAX       ; [this+0xc] = ~(this+8)
    [EBX] = [EBX+4] = [EBX+8] = [EBX+0xc] = 0      ; zero this+0x14..0x23
    [EDI+0x10] = 0
    CMP [ESI],0xc ; JZ reinit-done                 ; compares 0xdddddddd: not taken
    ECX = ESI ; CALL 0x60ecb0                      ; the node unlinker (bare RET)
    EAX = ESI+4 ; [EAX] = EAX ; NOT EAX            ; the re-init below
    [ESI] = 0xc ; [ESI+8] = EAX                    ; the list node is ready
  reinit-done:
    PUSH 4 ; ECX = EBX ; [EDI+0x24] = 3 ; CALL 0x6100b0   ; the sibling list grower
                                       ;   (object ECX, one stack word, RET 4)
    EBX = 0 ; [EBP-4] = 0                        ; the loop counter local
  loop (0x610ba0):
    ESI = [EDI+0x1c] + EBX                       ; the grower's array, stride 0xc
    CMP [ESI],4 ; JZ tail                        ; a ready entry: left as it is
    ECX = ESI ; CALL 0x60ecb0                    ; the node unlinker
    EAX = ESI+4 ; [EAX] = EAX ; NOT EAX ; [ESI] = 4 ; [ESI+8] = EAX
  tail (0x610bc1):
    EAX = [EBP-4] + 1 ; EBX += 0xc ; CMP EAX,[EDI+0x24] ; [EBP-4] = EAX
    JBE loop                                     ; inclusive: the counter passes
                                       ;   0..3 while the count field reads 3
    EAX = EDI ; POP EDI ; POP ESI ; POP EBX ; MOV ESP,EBP ; POP EBP ; RET

The loop bound is inclusive (`JBE`), so with the count field 3 the constructor
walks four entries at offsets 0x0, 0xc, 0x18 and 0x24 of the array the grower
left at this+0x1c. Each entry is a 12-byte list node: one already holding 4 is
skipped whole, one holding anything else goes through the unlinker and is
re-initialized to 4, a self pointer at +4 and the complement of that pointer
at +8. The `[EBP-4]` counter is the saved-ECX slot the entry pushes; the
epilogue pops past it and the bare `RET` leaves it below `ESP`.

Oracle: hook the two callees (the unlinker records its ECX node and answers a
sentinel; the grower records its ECX object and stack word, then stores the
case's array buffer into the object's +8 slot, which is this+0x1c), dirty-fill
the object block with 0xEE and the array buffer with 0x77, seed the eight
entry words from the case, run FUN_00610b30 with the object in ECX, then
compare the answer, the call trace, the object's first 0x28 bytes and the
buffer's 24 dwords against a model built from the inputs alone. Twelve
planted model faults must each be caught.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX

FUNC = 0x610B30
UNLINK = 0x60ECB0                # the node unlinker: ECX node, bare RET
GROW = 0x6100B0                  # the sibling list grower: ECX object, one word (ret 4)
VTABLE = 0x6E62C8                # the vtable word the constructor stores
LIST_MARK = 0xDDDDDDDD           # the not-ready mark the entry writes first
LIST_READY = 0xC                 # the list node's ready word
COUNT = 3                        # what this+0x24 takes before the grow
ENTRIES = 4                      # the inclusive loop walks COUNT+1 entries
ENT_SIZE = 0xC
ENT_SLOTS = 8                    # the buffer holds more entries than the loop walks
OBJ_SIZE = 0x40
FILL = 0xEE
BUF_BYTE = 0x77
FILL_DWORD = 0xEEEEEEEE
BUF_DWORD = 0x77777777
UNLINK_RET = 0xA5A5A5A5          # what the unlinker stand-in answers
GROW_RET = 0x5C5C5C5C            # what the grower stand-in answers
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MASK = 0xFFFFFFFF
LIMIT = 200_000


def model(case, world, mutation=None):
    """What the disassembly says the case produces. case = the eight entry
    seeds (an int or None to leave the buffer fill); world carries the rig's
    object and buffer addresses."""
    obj = world["obj"]
    buf = world["buf"]
    calls = []
    if mutation != "list_unlink_skipped":
        calls.append(("unlink", obj + 4))
    if mutation != "grow_skipped":
        calls.append(("grow", obj + 0x14, 3 if mutation == "grow_word_wrong" else 4))
    objmem = [
        FILL_DWORD if mutation == "vtable_not_stored" else VTABLE,
        LIST_MARK if mutation == "list_mark_wrong" else LIST_READY,
        (obj + 4) if mutation == "list_self_wrong" else (obj + 8) & MASK,
        (obj + 8) & MASK if mutation == "list_prev_uncomplemented"
        else ~(obj + 8) & MASK,
        FILL_DWORD if mutation == "field_10_not_zeroed" else 0,
        FILL_DWORD if mutation == "subobject_not_zeroed" else 0,
        FILL_DWORD if mutation == "subobject_not_zeroed" else 0,
        FILL_DWORD if mutation == "grow_skipped" else buf,
        FILL_DWORD if mutation == "subobject_not_zeroed" else 0,
        4 if mutation == "count_field_wrong" else COUNT,
    ]
    bufmem = [BUF_DWORD] * (ENT_SLOTS * 3)
    for i, seed in enumerate(case):
        if seed is not None:
            bufmem[i * 3] = seed & MASK
    bound = ENTRIES - 1 if mutation == "loop_off_by_one" else ENTRIES
    for i in range(bound):
        entry = buf + i * ENT_SIZE
        seed = case[i] if case[i] is not None else BUF_DWORD
        if seed == 4 and mutation != "entry_skip_dropped":
            continue
        if mutation != "loop_unlink_skipped":
            calls.append(("unlink", entry))
        bufmem[i * 3] = 4
        bufmem[i * 3 + 1] = (entry + 4) & MASK
        bufmem[i * 3 + 2] = ~(entry + 4) & MASK
    return {"eax": obj & MASK, "calls": calls,
            "objmem": tuple(v & MASK for v in objmem),
            "bufmem": tuple(bufmem)}


MUTATIONS = (
    "vtable_not_stored",
    "list_mark_wrong",
    "list_self_wrong",
    "list_prev_uncomplemented",
    "field_10_not_zeroed",
    "subobject_not_zeroed",
    "count_field_wrong",
    "grow_skipped",
    "grow_word_wrong",
    "list_unlink_skipped",
    "entry_skip_dropped",
    "loop_off_by_one",
)


def fixed_cases():
    """The eight hand-picked cases: the four walked entries already ready, the
    last walked entry working (the inclusive bound), the interleaved skip and
    work, the untouched buffer fill, seeded negatives and edges, and a buffer
    of ready entries past the walked range."""
    return [
        (4, 4, 4, 4, None, None, None, None),
        (4, 4, 4, 9, None, None, None, None),
        (5, 6, 7, 4, None, None, None, None),
        (None,) * 8,
        (4, 5, 4, 6, None, None, None, None),
        (0xFFFFFFFC, 3, 0, 4, None, None, None, None),
        (0x12345678, 4, 0x80000000, 0xFFFFFFFF, None, None, None, None),
        (4, 4, 4, 4, 4, 4, 4, 4),
    ]


def random_case(rng):
    pool = [4, rng.randint(-5, 5), rng.randint(0, MASK), rng.randint(0, 0xFFFF)]

    def seed():
        return rng.choice(pool + [None])

    return tuple(seed() for _ in range(ENT_SLOTS))


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                    # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, rig.world, mutation)
        for key in ("eax", "calls", "objmem", "bufmem"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


class Rig:
    """Dirty-fill the object block, fill the array buffer with 0x77 and seed
    its entry words from the case, hook the two callees (the grower stores
    the buffer into its object's +8 slot) and call FUN_00610b30 with the
    object in ECX."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.machine.hook(UNLINK, self.on_unlink, 0)
        self.machine.hook(GROW, self.on_grow, 1)
        self.calls = []
        self.world = {}
        self.buffer = 0

    def on_unlink(self, e):
        self.calls.append(("unlink", e.mu.reg_read(UC_X86_REG_ECX)))
        return UNLINK_RET

    def on_grow(self, e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        self.calls.append(("grow", ecx, e.arg(0)))
        e.w32(ecx + 8, self.buffer)
        return GROW_RET

    def run(self, case):
        m = self.machine
        self.calls = []
        obj = m.alloc(OBJ_SIZE, zero=False)
        m.mu.mem_write(obj, bytes([FILL]) * OBJ_SIZE)
        buf = m.alloc(ENT_SLOTS * ENT_SIZE, zero=False)
        m.mu.mem_write(buf, bytes([BUF_BYTE]) * (ENT_SLOTS * ENT_SIZE))
        for i, seed in enumerate(case):
            if seed is not None:
                m.w32(buf + i * ENT_SIZE, seed & MASK)
        self.buffer = buf
        self.world = {"obj": obj, "buf": buf}
        answer = m.call(FUNC, ecx=obj, limit=LIMIT, require_return=True) & MASK
        return {"eax": answer, "calls": list(self.calls),
                "objmem": tuple(m.r32(obj + i * 4) for i in range(0x28 // 4)),
                "bufmem": tuple(m.r32(buf + i * 4)
                                for i in range(ENT_SLOTS * 3))}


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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} stpl_list_ctor_b")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()