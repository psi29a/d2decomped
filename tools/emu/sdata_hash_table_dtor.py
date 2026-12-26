# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00450210 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python sdata_hash_table_dtor.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00450210

`sdata_hash_table_dtor` (the gap map's 135 bytes at 0x450210, last
instruction RET at 0x450296; ECX the TSHashTable<SGAMEDATA,HASHKEY_NONE>
object):

    PUSH -1 ; PUSH 0x6ca026 ; EAX := FS:[0] ; PUSH EAX ; FS:[0] := ESP
                                                        ; the SEH frame
    ESI := ECX                                          ; this
    [this+0] := 0x6d5e5c                                ; the vtable word back
    PUSH 1 ; CALL FUN_0044fa00                          ; (ECX=this, one stack
                                                        ;   word: the flags mode)
    ECX := this+0x14 ; CALL FUN_0044ff60                ; the bucket arrays freed
    ESI := this+4  ; ECX := ESI ; CALL FUN_0044f8e0     ; the record list cleared
    EDX := [this+8]                                     ; the link pair at +8/+0xc
    EAX := this+8
    EDX == 0 -> skip                                    ; a zero head is left alone
    w1 := [EAX+4]
    s32(w1) >= 0 -> w1 := w1 + (&link - [EDX+4])        ; the Storm unlink rule:
    else         -> w1 := ~w1                           ; relink past this node
    [w1] := EDX                                         ; (net_list_destroy_a.md;
    [[EAX]+4] := [EAX+4]                                ;  same block as there)
    [EAX] := 0 ; [EAX+4] := 0                           ; the patch write, then
                                                        ; the pair is cleared
    ECX := FS:[EBP-0xc-ish cookie slot] ; POP ESI ; FS:[0] restored ; RET

net-join.md describes it as "TSHashTable<SGAMEDATA,HASHKEY_NONE>'s destructor,
... its vtable (0x6d5e5c) back, FUN_0044fa00(1), the buckets freed
(FUN_0044ff60), the record list emptied and its head unlinked"; the callers
per XrefsTo on 2026-12-24 are FUN_00450550 (the deleting destructor) and
FUN_00450760 (TSHashTableReuse's destructor). The tail is the unlink block
documented in net_list_destroy_a.md at &link = this+8. EAX still holds
this+8 at the RET on both tail paths, so the return value is observable.

Hook rationale: FUN_0044FA00 takes its mode word on the stack and ends in
`ret 4` (disassembly 0x44fa8b), so it is hooked with one stack word and logs
(ECX, the word); FUN_0044FF60 and FUN_0044F8E0 end in bare RETs and log their
ECX. The function itself writes only the vtable word, the link pair, the
relink destination and `[w0+4]`, so the observables are those words (with
canaries at the untouched offsets), the event log and the return value. Fixed
cases cover a zero head left alone, the negative-arm tail, the positive-arm
tail with the patch word watched, pre-set vtable junk and a canary field
sweep; random cases vary every planted word within those shapes. Every mutant
is caught by a fixed case, so `--count 1` proves the same as the full run. The
mutants: vtable_not_stored, wrong_vtable_word, skip_table_dtor_call,
flags_word_is_two, skip_buckets_call, buckets_offset_off4,
skip_list_clear_call, zero_guard_removed, decode_unsigned,
no_unconditional_patch.

Re-check: Ghidra headless `Disasm 0x450210 0x450298`, `XrefsTo 0x450210`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

MASK = 0xFFFFFFFF
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x450210                  # sdata_hash_table_dtor
VTABLE_WORD = 0x6D5E5C           # the vtable the destructor restores
FN_FLAGS_FREE = 0x44FA00         # (ECX=this, stack word), ends `ret 4`
FN_BUCKETS = 0x44FF60            # ECX=this+0x14, bare RET
FN_LIST_CLEAR = 0x44F8E0         # ECX=this+4, bare RET
ARENA_SIZE = 0x400               # one block holds the object, targets and slack
CALL_LIMIT = 20000

MUTATIONS = ("vtable_not_stored", "wrong_vtable_word", "skip_table_dtor_call",
             "flags_word_is_two", "skip_buckets_call", "buckets_offset_off4",
             "skip_list_clear_call", "zero_guard_removed", "decode_unsigned",
             "no_unconditional_patch")

OBSERVABLES = ("events", "memory", "ret")

# the object's watched window: +0 the vtable word, +8/+0xc the link pair, and
# every other offset as a canary (the helpers are hooked, so nothing else moves)
WINDOW = range(0, 0x2C, 4)


def model(case, mutation=None):
    """The observables from the case and the disassembly alone."""
    words = dict(case["init"])
    events = []

    def read(address):
        return words.get(address & MASK, 0) & MASK

    def write(address, value):
        words[address & MASK] = value & MASK

    obj = case["obj"]
    if mutation != "vtable_not_stored":
        write(obj, (VTABLE_WORD + 4) if mutation == "wrong_vtable_word" else VTABLE_WORD)
    if mutation != "skip_table_dtor_call":
        word = 2 if mutation == "flags_word_is_two" else 1
        events.append(("table_dtor", obj & MASK, word))
    buckets = (obj + 0x10) if mutation == "buckets_offset_off4" else (obj + 0x14)
    if mutation != "skip_buckets_call":
        events.append(("buckets", buckets & MASK))
    clear_base = obj if mutation == "list_base_off4" else (obj + 4) & MASK
    if mutation != "skip_list_clear_call":
        events.append(("list_clear", clear_base & MASK))

    link = (obj + 8) & MASK
    first = read(link)
    skip = first == 0
    if mutation == "zero_guard_removed":
        skip = False
    if not skip:
        second = read(link + 4)
        negative = second >= 0x8000_0000 and mutation != "decode_unsigned"
        if negative:
            dest = (~second) & MASK
        else:
            dest = (second + link - read(first + 4)) & MASK
        write(dest, first)
        if mutation != "no_unconditional_patch":
            write(first + 4, second)
        write(link, 0)
        write(link + 4, 0)

    memory = {address: words.get(address, 0) & MASK for address in case["watch"]}
    return {"events": tuple(events), "memory": memory, "ret": (obj + 8) & MASK}


def plan(base, head="zero", arm="negative"):
    """Plant one shape and return the case. The object sits at base+0x40; its
    link pair is at +8/+0xc. `head` zero leaves the pair alone; otherwise the
    first word points at the target block at base+0x140, whose +4 word must be
    mapped for the patch write either way. The relink destination is a watched
    slack slot: the negative arm encodes it as its complement, the positive one
    plants `[w0+4]` so the fold lands on it."""
    words = {}

    def put(address, value):
        words[address & MASK] = value & MASK

    obj = (base + 0x40) & MASK
    target = (base + 0x140) & MASK
    slack = [((base + 0x1C0) + 0x40 * i) & MASK for i in range(3)]
    dest = slack[0] if arm == "negative" else slack[1]

    for offset in WINDOW:                    # canaries over the whole window
        put(obj + offset, 0xC000_0000 | offset)
    put(obj, 0xBADF_0000)                    # the vtable word starts as junk

    if head == "zero":
        put(obj + 8, 0)
        put(obj + 0xC, 0xD1CE_0000 | (arm == "negative"))
    else:
        put(target + 4, 0xE5E5_E500)         # readable for the patch either way
        put(obj + 8, target)
        if arm == "negative":
            put(obj + 0xC, (~dest) & MASK)   # dest = ~w1 lands on the slack slot
        else:
            forward = 0x0005_0000           # a positive second word
            put(obj + 0xC, forward)
            put(target + 4, (forward + obj + 8 - dest) & MASK)
    return {"obj": obj, "init": words,
            "watch": sorted(set(words) | set(slack))}


def fixed_cases(base):
    """The covering configurations; see the module docstring. Every case shares
    the arena: setup() zeroes it and replants, so nothing leaks between cases."""
    return [
        plan(base, head="zero", arm="negative"),       # a zero head left alone
        plan(base, head="target", arm="negative"),     # the negative-arm tail
        plan(base, head="target", arm="positive"),     # the positive-arm tail
        plan(base, head="zero", arm="positive"),       # zero head, other junk
    ]


def random_case(rng, base):
    """A random shape: head zero or pointing at the target block, either arm."""
    return plan(base, head=rng.choice(("zero", "target")),
                arm=rng.choice(("negative", "positive")))


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


class Rig:
    """One emulator; each case zeroes the arena, plants its words and calls.
    The three helpers are hooked: the flags free with one stack word (its
    `ret 4` at 0x44fa8b), the other two bare."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        machine = self.machine
        machine.hook(FN_FLAGS_FREE, self.on_table_dtor, 1)
        machine.hook(FN_BUCKETS, self.on_buckets, 0)
        machine.hook(FN_LIST_CLEAR, self.on_list_clear, 0)
        self.base = machine.alloc(ARENA_SIZE) & MASK

    def on_table_dtor(self, c):
        """The flags free: log the object and the mode word; answer 0."""
        ecx = c.mu.reg_read(UC_X86_REG_ECX) & MASK
        self.events.append(("table_dtor", ecx, c.arg(0) & MASK))
        return 0

    def on_buckets(self, c):
        """The bucket-array free: log the object word it receives; answer 0."""
        self.events.append(("buckets", c.mu.reg_read(UC_X86_REG_ECX) & MASK))
        return 0

    def on_list_clear(self, c):
        """The record-list clear: log its base; answer 0."""
        self.events.append(("list_clear", c.mu.reg_read(UC_X86_REG_ECX) & MASK))
        return 0

    def setup(self, case):
        machine = self.machine
        self.events = []
        for offset in range(0, ARENA_SIZE, 4):
            machine.w32(self.base + offset, 0)
        for address, value in case["init"].items():
            machine.w32(address, value)

    def run(self, case):
        """Call FUN_00450210 with the object in ECX and check it returns
        cleanly; EAX holds this+8 at the RET on both tail paths."""
        machine = self.machine
        eax = machine.call(FUNC, ecx=case["obj"], limit=CALL_LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        expected = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != expected:
            raise RuntimeError(f"FUN_{FUNC:08X} left ESP at 0x{esp:08x}")
        return eax & MASK

    def memory(self, case):
        return {address: self.machine.r32(address) for address in case["watch"]}


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases(rig.base)
    while len(cases) < count:
        cases.append(random_case(rng, rig.base))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        try:
            rig.setup(case)
            got_ret = rig.run(case)
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08X}: {err}"
        got = {"events": tuple(rig.events), "memory": rig.memory(case), "ret": got_ret}
        want = model(case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08X} {name}: "
                        f"got={brief(got[name])} want={brief(want[name])} "
                        f"spec={brief(case)}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08X} sdata_hash_table_dtor")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08X}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()