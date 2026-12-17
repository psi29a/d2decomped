# SPDX-License-Identifier: GPL-3.0-or-later
r"""sbig_clear against game.exe (FUN_00421d80).

    cd tools/emu && .venv/bin/python sbig_clear.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00421d80

FUN_00421d80 (`0x421d80..0x421e01`, fastcall ECX a composite SBig record, plain
RET) is `sbig_clear` (sbig-clear.md). It frees the record's .E byte buffer at
+0x160 when non-null (SMemFree with the tag 0x708880 ".E", line -2, flags 0),
destroys the sixteen 0x14-byte sub-numbers at +0x14 through
eh_vector_destructor_iterator (base +0x14, stride 0x14, count 0x10, dtor
sbig_free_digits 0x421810 — it calls the destructor back to front), then frees
the record's own .I dword buffer at +8 when non-null (tag 0x708874 ".I"). Both
deleters of composite records call it first: sbig_delete (FUN_00424e40) and
sbig_delete_flagged (FUN_00423820). The record layout is the one
sbig_temps_ctor builds (source-frontier.md:57) and the .E/.I tags are the ones
source-sbig-arrays.md:9 documents.

## Oracle

The three internal calls are hooks: SMemFree answers a planted random value
keyed by its tag argument, the iterator answers one of its own. The event order,
arguments and tag identity are computed from the record's fields before the call
runs and compared with what game.exe produced; the record's +8/+0x160 pointers
must survive the clear dangling. The final registers carry the claim too: EAX is
the last callee's answer, ECX comes back as the stack cookie ([0x749de0] XOR the
frame base — the prologue pushes it and the first epilogue POP takes it), ESI
comes back as the value the caller had (the body reloads ESI with the .I buffer
but the saved register is popped over it), and the SEH chain pointer planted at
the TEB must be restored to that pointer. Fixed cases cover both buffers set,
each buffer null alone and both null; random cases re-roll those choices.
Thirteen planted defects — `tag_wrong_e`, `iter_first`, `null_e_still_freed`,
`null_i_still_freed`, `stride_wrong`, `count_wrong`, `dtor_wrong`, `base_wrong`,
`eax_first_free`, `esi_body_value`, `ecx_is_object`, `chain_not_restored` and
`fields_zeroed` — diverge on a fixed case, so each is caught at the default
count and at `--count 1`.
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import (
    UC_X86_REG_EAX,
    UC_X86_REG_EBX,
    UC_X86_REG_ECX,
    UC_X86_REG_EDX,
    UC_X86_REG_EDI,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x421D80            # sbig_clear: fastcall ECX the record, plain RET
SMEM_FREE = 0x412650       # SMemFree(ptr, file, line, flags), ret 0x10 (chat-ignorelist.md:176)
ITERATOR = 0x686AD1        # eh_vector_destructor_iterator, ret 0x10 at 0x686b19
TAG_E = 0x708880           # the ".E" tag of the byte buffer site
TAG_I = 0x708874           # the ".I" tag of the sub-number and dword-buffer sites
DTOR = 0x421810            # sbig_free_digits: SMemFree(+8, .I, -2, 0) when non-null
SUB_OFF = 0x14             # the sixteen 0x14-byte sub-numbers start here
SUB_STRIDE = 0x14
SUB_COUNT = 0x10
E_BUF_OFF = 0x160          # the record's .E byte buffer pointer
I_BUF_OFF = 0x8            # the number's own .I dword buffer
REC_SIZE = 0x170           # the record spans to +0x164 (sbig_temps_ctor, source-frontier.md:57)
COOKIE = 0x749DE0          # __security_cookie; ECX comes back as cookie XOR the frame base
LINE = 0xFFFFFFFE          # SMemFree's line argument, -2
FLAGS = 0
CALL_LIMIT = 200
D_EAX = 0xE11E5A7B         # what the caller's registers hold; only EAX changes through the calls
D_EBX = 0xB3E8C0DE
D_EDX = 0x5A5AF00D
D_ESI = 0xC1E51DE5
D_EDI = 0xD1DA24D0
CHAIN = 0x1A2B3C4D         # the planted "previous chain" value at the TEB; it must come back
CHAIN_DEFAULT = 0xFFFFFFFF # what Emu installs at the TEB before any case plants CHAIN


def frame_base():
    """The ESP m.call leaves the function with RET_MAGIC at (minus four)."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


class Rig:
    """Runs FUN_00421d80 on game.exe with the three calls hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.answers = {}          # tag -> this case's SMemFree answer
        self.iter_answer = 0

    def install(self):
        m = self.machine
        for tag, text in ((TAG_E, b".E"), (TAG_I, b".I")):
            if m.read(tag, 2) != text:
                raise SystemExit(f"tag {tag:#x} is not {text!r}")
        m.w32(emu.TEB, CHAIN)      # FS:[0] lives at the TEB base (emu.py); a value nothing restores by luck

        def free_hook(e):
            self.events.append(("free", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
            return self.answers[e.arg(1)]

        def iter_hook(e):
            self.events.append(("iter", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
            return self.iter_answer

        m.hook(SMEM_FREE, free_hook, 4)    # ret 0x10: the stub pops the four pushed arguments
        m.hook(ITERATOR, iter_hook, 4)     # likewise; confirmed RET 0x10 at 0x686b19

    def plan(self, case):
        """Plant the record and its buffers, and this case's hook answers."""
        m = self.machine
        rng = case["_rng"]
        e_buf = m.alloc(0x28) if case["e_buf"] else 0
        i_buf = m.alloc(0x28) if case["i_buf"] else 0
        record = m.alloc(REC_SIZE)
        m.w32(record + E_BUF_OFF, e_buf)
        m.w32(record + I_BUF_OFF, i_buf)
        answer_e, answer_i, answer_iter = rng.sample(range(0x1000, 0xF0000000), 3)
        self.answers = {TAG_E: answer_e, TAG_I: answer_i}
        self.iter_answer = answer_iter
        case["_record"] = record
        case["_e_buf"], case["_i_buf"] = e_buf, i_buf
        case["_ax_e"], case["_ax_i"], case["_ax_iter"] = answer_e, answer_i, answer_iter


def expected_events(case, mutation=None):
    events = []
    if case["_e_buf"] or mutation == "null_e_still_freed":
        tag = TAG_I if mutation == "tag_wrong_e" else TAG_E
        events.append(("free", case["_e_buf"], tag, LINE, FLAGS))
    if mutation == "iter_first":
        return [expected_iter(case, mutation)] + events
    events.append(expected_iter(case, mutation))
    if case["_i_buf"] or mutation == "null_i_still_freed":
        events.append(("free", case["_i_buf"], TAG_I, LINE, FLAGS))
    return events


def expected_iter(case, mutation=None):
    base = case["_record"] + (SUB_OFF + 4 if mutation == "base_wrong" else SUB_OFF)
    stride = SUB_STRIDE + 4 if mutation == "stride_wrong" else SUB_STRIDE
    count = SUB_COUNT - 1 if mutation == "count_wrong" else SUB_COUNT
    dtor = DTOR + 0x20 if mutation == "dtor_wrong" else DTOR
    return ("iter", base, stride, count, dtor)


def expected_final(case, mutation):
    canary = (Rig.cookie ^ (frame_base() - 8)) & 0xFFFFFFFF
    eax = case["_ax_e"] if mutation == "eax_first_free" else case["_ax_i"] if case["_i_buf"] else case["_ax_iter"]
    ecx = case["_record"] if mutation == "ecx_is_object" else canary
    if mutation == "esi_body_value":
        esi = case["_i_buf"]          # what the body leaves in ESI at 0x421ddb, 0 when null
    else:
        esi = D_ESI
    chain = CHAIN_DEFAULT if mutation == "chain_not_restored" else CHAIN
    return {"eax": eax, "ecx": ecx, "esi": esi, "chain": chain}


def fixed_cases():
    return [
        {"e_buf": True, "i_buf": True},     # the full sequence: .E free, iterator, .I free
        {"e_buf": False, "i_buf": True},    # no .E free; EAX must be the .I free's answer
        {"e_buf": True, "i_buf": False},    # no .I free; EAX must be the iterator's answer
        {"e_buf": False, "i_buf": False},   # only the iterator runs
    ]


def random_case(rng):
    return {"e_buf": rng.random() < 0.75, "i_buf": rng.random() < 0.75}


MUTATIONS = [
    "tag_wrong_e",            # the .E site's free carries the ".I" tag
    "iter_first",             # the iterator runs before both frees
    "null_e_still_freed",     # a null .E buffer is freed anyway (with 0 as the pointer)
    "null_i_still_freed",     # a null .I buffer is freed anyway (with 0 as the pointer)
    "stride_wrong",           # the iterator's stride is 0x18, not 0x14
    "count_wrong",            # the iterator destroys 15 sub-numbers, not 16
    "dtor_wrong",             # a different destructor than sbig_free_digits
    "base_wrong",             # the sub-number array base is off by one slot
    "eax_first_free",         # EAX keeps the .E free's answer instead of the last callee's
    "esi_body_value",         # ESI comes back as the body reloaded it, not the caller's value
    "ecx_is_object",          # ECX comes back as the record pointer, not the cookie XOR frame base
    "chain_not_restored",     # the SEH chain pointer is left at the end-of-chain default
    "fields_zeroed",          # the clear zeroes +8 and +0x160 instead of leaving them dangling
]


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    for number in range(max(count, len(FIXED))):
        case = FIXED[number] if number < len(FIXED) else random_case(rng)
        case["_rng"] = rng
        rig.plan(case)                    # plant first: the model reads only planted inputs and constants
        want_events = expected_events(case, mutation)
        want_final = expected_final(case, mutation)
        result = run(rig, case)
        events = result["events"]
        if len(events) != len(want_events):
            return f"case {number}: {len(events)} events, expected {len(want_events)}: {events!r} vs {want_events!r}"
        for index, (got, want) in enumerate(zip(events, want_events, strict=True)):
            if got != want:
                return f"case {number}: event {index}: got {got!r}, expected {want!r}"
        for name, sentinel in (("ebx", D_EBX), ("edi", D_EDI), ("edx", D_EDX)):
            if result[name] != sentinel:
                return f"case {number}: {name.upper()} came back {result[name]:#x}, expected {sentinel:#x}"
        for name in ("eax", "ecx", "esi"):
            if result[name] != want_final[name]:
                return f"case {number}: {name.upper()} {result[name]:#x}, expected {want_final[name]:#x}"
        if result["esp"] != frame_base():
            return f"case {number}: ESP {result['esp']:#x}, expected {frame_base():#x}"
        if result["chain"] != want_final["chain"]:
            return f"case {number}: the TEB chain is {result['chain']:#x}, expected {want_final['chain']:#x}"
        want_fields = (0, 0) if mutation == "fields_zeroed" else (case["_e_buf"], case["_i_buf"])
        got_fields = (result["e_field"], result["i_field"])
        if got_fields != want_fields:
            return (f"case {number}: record +{E_BUF_OFF:#x}/+{I_BUF_OFF:#x} hold "
                    f"{got_fields[0]:#x}/{got_fields[1]:#x}, expected {want_fields[0]:#x}/{want_fields[1]:#x}")
    return None


FIXED = fixed_cases()
Rig.cookie = 0                  # set in main before any compare


def run(rig, case):
    """Call the function once and read the post-call facts; EIP must be back at RET_MAGIC."""
    m = rig.machine
    rig.events.clear()
    m.call(FUNC, ecx=case["_record"], edx=D_EDX, limit=CALL_LIMIT,
           regs={"eax": D_EAX, "ebx": D_EBX, "esi": D_ESI, "edi": D_EDI})
    if m.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
    return {
        "events": list(rig.events),
        "eax": m.mu.reg_read(UC_X86_REG_EAX) & 0xFFFFFFFF,
        "ebx": m.mu.reg_read(UC_X86_REG_EBX) & 0xFFFFFFFF,
        "ecx": m.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
        "edx": m.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF,
        "esi": m.mu.reg_read(UC_X86_REG_ESI) & 0xFFFFFFFF,
        "edi": m.mu.reg_read(UC_X86_REG_EDI) & 0xFFFFFFFF,
        "esp": m.mu.reg_read(UC_X86_REG_ESP) & 0xFFFFFFFF,
        "chain": m.r32(emu.TEB),
        "e_field": m.r32(case["_record"] + E_BUF_OFF),
        "i_field": m.r32(case["_record"] + I_BUF_OFF),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be at least 1; the fixed cases run regardless")
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    rig.install()
    Rig.cookie = rig.machine.r32(COOKIE)
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(FIXED))} calls of FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()