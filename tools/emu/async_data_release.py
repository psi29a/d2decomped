# SPDX-License-Identifier: GPL-3.0-or-later
r"""async_data_release against game.exe (FUN_0040ab00).

    cd tools/emu && .venv/bin/python async_data_release.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0040ab00

FUN_0040ab00 is the teardown of one asynchronous-data record (the 0x54-byte
record d2d_async_data_create builds, tagged `Asy` at +0x48). Its callers, from
`XrefsTo` measured 2026-12-18: d2d_spritecache_async_cancel (which frontier-ring.md
describes), FUN_004823e0 and FUN_0060a9d0 (both unnamed in names.tsv). It is a
fastcall on the record pointer ECX with no stack argument and a plain `RET`
after `POP ESI`. Inputs it reads: the magic word at +0x48, the pending-block
pointer at +0x4, the event-pointer pair at +0x38 (its first word is a Storm
handle), the sfile handle at +0x3c and the list link at +0x50.

Flow, from the disassembly of 0x40ab00..0x40abd2 (read 2026-12-18):

- A null record runs the diagnostic trio first — line 0x290 pushed into
  FUN_00408090 (assert_caller_address), its answer and the empty string at
  0x6cc837 into FUN_00408a60, then -1 into FUN_00681e09 — and keeps going.
- The magic gate: [rec+0x48] & 0xfffffff0 must equal 0x41737960; a failure runs
  the same trio with line 0x291 (it JMPs back into the first one) and then also
  keeps going, re-reading +0x48 after the exit call returns.
- Bit 3 of that word unlinks the record from the global list whose head slot is
  DAT_0075af90: walk from the head through each node's +0x50 link until a node
  equals the record, then store [rec+0x50] into the slot where it was found. The
  loop has no end check of its own, so the record must be in the list or the
  walk never lands.
- async_data_done (FUN_0040a7f0) runs on the record; a nonzero answer skips the
  close block. With zero: sfile_close_checked (FUN_0041a930, one stack word) on
  [rec+0x3c], then WaitForSingleObject through the import slot at 0x6cc230 with
  the handle taken from [[rec+0x38]] and a -1 timeout (its answer unused), then
  async_data_finish (FUN_0040a4c0).
- Bit 1 of +0x48 releases the pending block: with [rec+0x3c] zero it runs the
  trio with line 0x2c3 — which re-enters through the magic gate, not past it —
  otherwise FUN_0040b480 (three stack words, returns 1) runs with the pool from
  [rec+0x4] in ECX and the node from [rec+0x3c] in EDX, line 0x2c6; then +0x48
  is masked with 0xf, preserving its low four flag bits, and +0x3c is zeroed.
- Finally the same FUN_0040b480 release runs with [rec+0x4] in ECX, the record
  itself in EDX and line 0x2cd, then `POP ESI; RET`.

The exit hook (nstack 1, as align_64_plus_8.py measured) hands back control, so
the oracle patches +0x48 inside it to keep a tripped gate from looping forever;
for a null record page 0 is mapped and patched through address 0.

## Oracle

Every callee above is hooked (plus the WaitForSingleObject import slot): the
model mirrors the branch structure — null trio, gate re-entry through the exit,
the list unlink with its post-state, the done-gated close block, the pending
block including its zero-handle trio and the flag clearing — and predicts the
event stream plus the final words at +0x48, +0x3c, the head slot and each node
link. Seven fixed cases cover a null record resuming through a patched gate, a
bad-magic record whose exit patch turns bit 3 on for a mid-list unlink, an
unlink at the list head with the close block skipped, a done-zero that closes
and finishes, a pending release that clears its flags, a zero-handle pending
block whose trio re-enters the gate and calls async_data_done a second time,
and a minimal final-release-only record; random cases re-roll the flag bits,
the handle, the list position and the done answers. Ten planted defects —
`null_trio_line`, `magic_gate_always_ok`, `bad_magic_line`, `unlink_wrong_slot`,
`done_inverted`, `finish_dropped`, `wfsowait_timeout`, `pending_mask_bit4`,
`pending_zero_inverted` and `pending_no_clear` — each diverge on a fixed case
(the self-check proves it) and are caught at the default count and at
`--count 1`.

The name below follows the async_data_* family in names.tsv; the tracing agent
chose it.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import UC_PROT_ALL
from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x40AB00            # async_data_release: fastcall on the record, plain RET
ASSERT = 0x408090          # assert_caller_address: hands back its call site
REPORT = 0x408A60          # FUN_00408a60: the diagnostic printer
FATAL_EXIT = 0x681E09      # the exit(-1); nstack 1 as align_64_plus_8 measured
DONE = 0x40A7F0            # async_data_done, fastcall
SFILE_CLOSE = 0x41A930     # sfile_close_checked: one stack word (RET 4)
FINISH = 0x40A4C0          # async_data_finish, fastcall
RELEASE = 0x40B480         # the debug release helper: three stack words, returns 1
WFSO_IAT = 0x6CC230        # the WaitForSingleObject import slot
LIST_HEAD = 0x75AF90       # DAT_0075af90, the global list head word
MAGIC_MASK = 0xFFFFFFF0    # the gate compares +0x48 through this mask
MAGIC_OK = 0x41737960      # "Asy" tag base; the low nibble carries the flags
EMPTY_STR = 0x6CC837       # the empty file name string
TAG = 0x6CD5E8             # the release helper's file/tag word
RA_SITE = 0x40AB11         # every trio's CALL site, which assert hands back
LINE_NULL = 0x290          # the null record's line
LINE_BAD_MAGIC = 0x291     # the failed gate's line
LINE_PENDING = 0x2C3       # the zero-handle pending block's line
RELEASE_LINE_PENDING = 0x2C6
RELEASE_LINE_FINAL = 0x2CD
M32 = 0xFFFFFFFF

# One region per case, sliced at fixed offsets so the model and the run share
# the same addresses: record block, three list nodes, the event handle.
REGION = 0x310
REC_OFF = 0x00
NODE_OFFS = (0x80, 0x100, 0x180)
EV_OFF = 0x200

BUF_PTR = 0xFEE1DECE       # a stand-in for [rec+0x4], never dereferenced
EV_HANDLE = 0xBADF00D0     # the handle word at [[rec+0x38]]

BASE_SP = emu.STACK + emu.STACK_SIZE - 0x1000


class CaseFailure(Exception):
    pass


CLAIMS = ("null_trio_line", "magic_gate_always_ok", "bad_magic_line",
          "unlink_wrong_slot", "done_inverted", "finish_dropped",
          "wfsowait_timeout", "pending_mask_bit4", "pending_zero_inverted",
          "pending_no_clear", "final_line_wrong")


def entry(magic=MAGIC_OK, handle=0, rec_next=0, chain=(), done_answers=(1,),
          exit_patch=None, null=False):
    """One spec: the record's words plus an optional list membership.

    `chain` is a sequence of node roles ("REC" for the record itself); each
    node's +0x50 link points at the next role, and the last one links to 0.
    """
    return dict(magic=magic, handle=handle, rec_next=rec_next, chain=list(chain),
                done_answers=list(done_answers), exit_patch=exit_patch, null=null)


FIXED = [
    ("null_record_trio_resumes",
     entry(magic=0x12345678, null=True, done_answers=[1]),
     "a null record runs the 0x290 trio; the patched gate passes and it releases once"),
    ("bad_magic_patched_unlink_mid_list",
     entry(magic=0xDEADBEEF, handle=0xC0FFEE, rec_next="N2",
           chain=["N0", "REC", "N1"], done_answers=[1],
           exit_patch=MAGIC_OK | 8),
     "the failed gate's trio patches bit 3 on and the record unlinks from mid-list"),
    ("unlink_at_head_close_skipped",
     entry(magic=MAGIC_OK | 8, rec_next="N0", chain=["REC", "N1"],
           done_answers=[1]),
     "bit 3 unlinks at the head slot; a nonzero done answer skips the close block"),
    ("done_zero_closes_and_finishes",
     entry(magic=MAGIC_OK | 1, handle=0x5EED, done_answers=[0]),
     "a zero done answer closes the sfile, waits on the event and finishes the record"),
    ("pending_release_clears_flags",
     entry(magic=MAGIC_OK | 2, handle=0xABBA, done_answers=[1]),
     "bit 1 releases the pending block, ANDs +0x48 down to 0xf and zeroes +0x3c"),
    ("pending_zero_handle_trio_reenters_gate",
     entry(magic=MAGIC_OK | 2, handle=0, done_answers=[1, 1],
           exit_patch=MAGIC_OK),
     "the zero-handle trio re-enters through the gate; async_data_done runs again"),
    ("final_release_only",
     entry(magic=MAGIC_OK, done_answers=[1]),
     "a plain record runs one done and the final release, nothing else"),
]


def resolve(spec):
    """Materialise the region roles into addresses (the model and the run agree)."""
    region = spec["_region"]
    role_addr = {"REC": 0 if spec["null"] else region + REC_OFF}
    for index in range(len(NODE_OFFS)):
        role_addr[f"N{index}"] = region + NODE_OFFS[index]
    evptr = region + EV_OFF
    chain_roles = spec["chain"]
    chain_addrs = [role_addr[role] for role in chain_roles]
    if not spec["null"] and (bits_of(spec["magic"]) & 8):
        assert "REC" in chain_roles, "bit 3 needs the record in its list"
    rec_next = (spec["rec_next"] if isinstance(spec["rec_next"], int)
                else role_addr[spec["rec_next"]] if spec["rec_next"] else 0)
    base = 0 if spec["null"] else region + REC_OFF
    return dict(base=base, evptr=evptr, chain_addrs=chain_addrs,
                rec_next=rec_next, nodes=region)


def bits_of(word):
    return word & 0xF


def plan(spec, claim=None):
    """The event stream and the expected final words for one spec."""
    r = spec["_resolved"]
    base = r["base"]
    events = []
    m = spec["magic"] & M32
    handle = spec["handle"]
    answers = list(spec["done_answers"])       # a per-run copy; the rig has its own

    # The slot words the unlink walk reads and may write: the head plus each
    # node's +0x50 link (REC's own link included).
    slots = {LIST_HEAD: r["chain_addrs"][0] if r["chain_addrs"] else 0}
    for index, addr in enumerate(r["chain_addrs"]):
        if addr == base and not spec["null"]:
            continue                       # the record's link is spec'd directly
        slots[addr + 0x50] = (r["chain_addrs"][index + 1]
                              if index + 1 < len(r["chain_addrs"]) else 0)
    if not spec["null"]:
        slots[base + 0x50] = r["rec_next"]

    def tri(line):
        events.append(("assert", line))
        events.append(("app_error", EMPTY_STR, RA_SITE))
        events.append(("exit", -1 & M32))
        return (spec.get("exit_patch") or MAGIC_OK) & M32

    def do_unlink():
        addr = LIST_HEAD
        found = None
        for _ in range(2 * len(slots) + 4):
            cur = slots.get(addr, 0)
            if cur == base:
                found = addr
                break
            addr = cur + 0x50
        if found is None:
            raise CaseFailure("the record never appears in the list")
        write_to = LIST_HEAD if claim == "unlink_wrong_slot" else found
        slots[write_to] = r["rec_next"]

    if spec["null"]:
        # a null record runs the 0x290 trio before anything else reads it
        m = tri(LINE_NULL - 1 if claim == "null_trio_line" else LINE_NULL)

    while True:
        # ---- the magic gate at 0x40ab26; a tripped gate re-enters through it
        gate_failed = (m & MAGIC_MASK) != MAGIC_OK
        if claim == "magic_gate_always_ok":
            gate_failed = False             # the gate never blocks for this mutant
        if gate_failed:
            line = LINE_BAD_MAGIC + (2 if claim == "bad_magic_line" else 0)
            m = tri(line)
            continue

        # ---- bit 3: unlink from the global list (memory only, no events)
        if m & 8:
            do_unlink()

        # ---- async_data_done; zero starts the close block
        events.append(("done", base))
        answer = answers.pop(0) if answers else m & 1
        result = (answer ^ 1) & 1 if claim == "done_inverted" else answer
        if result == 0:
            events.append(("sfile_close", handle))
            events.append(("wfsowait", EV_HANDLE,
                           0 if claim == "wfsowait_timeout" else -1 & M32))
            if claim != "finish_dropped":
                events.append(("finish", base))

        # ---- bit 1: the pending block; a zero handle re-enters through the gate
        bit = 4 if claim == "pending_mask_bit4" else 2
        if m & bit:
            release_it = (handle != 0) if claim != "pending_zero_inverted" else (handle == 0)
            if release_it:
                events.append(("release", BUF_PTR, TAG,
                               RELEASE_LINE_PENDING, 0, handle))
                m &= 0xF
                if claim != "pending_no_clear":
                    handle = 0
            else:
                m = tri(LINE_PENDING)
                continue

        # ---- the final release and RET
        events.append(("release", BUF_PTR, TAG,
                       RELEASE_LINE_FINAL + (1 if claim == "final_line_wrong" else 0),
                       0, base))
        break

    expect = {base + 0x48: m & M32, base + 0x3C: handle & M32}
    expect.update(slots)
    return events, expect


def random_case(rng):
    magic = MAGIC_OK | rng.choice([0, 1, 8, 2, 9])
    bits = bits_of(magic)
    handle = rng.choice([0, rng.randrange(0x1000, 0xF0000)])
    done_answers = [rng.choice([0, 1])]
    exit_patch = None
    chain_roles = []
    rec_next = 0
    if bits & 8:
        # the record must appear in the list; put it at a random position
        length = rng.choice([2, 3])
        roles = [f"N{i}" for i in range(length)]
        chain_roles = list(roles)
        chain_roles.insert(rng.randrange(length), "REC")
        rec_index = chain_roles.index("REC")
        if rec_index + 1 < len(chain_roles):
            rec_next = chain_roles[rec_index + 1]   # resolved to an address later
    if (bits & 2) and handle == 0:
        # the zero-handle trio patches through the gate; done runs a second time
        exit_patch = MAGIC_OK
        done_answers.append(rng.choice([0, 1]))
    return entry(magic=magic, handle=handle, rec_next=rec_next,
                 chain=chain_roles, done_answers=done_answers,
                 exit_patch=exit_patch, null=False)


class Rig:
    """Hooks the teardown's callees; records their calls and answers."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.done_answers = [1]
        self.exit_word = (0, MAGIC_OK)      # the address to patch, its value
        self.wfsowait_result = 0
        machine.mu.mem_map(0, 0x1000, UC_PROT_ALL)   # so a null record's words read
        machine.hook(ASSERT, self.on_assert, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(FATAL_EXIT, self.on_exit, 1)
        machine.hook(DONE, self.on_done, 0)
        machine.hook(SFILE_CLOSE, self.on_sfile_close, 1)
        machine.hook(FINISH, self.on_finish, 0)
        machine.hook(RELEASE, self.on_release, 3)
        stub = int.from_bytes(machine.mu.mem_read(WFSO_IAT, 4), "little")
        name, _old = machine.slots[stub]
        machine.slots[stub] = (name, self.on_wfsowait)

    def on_assert(self, e):
        site = e.r32(e.mu.reg_read(UC_X86_REG_ESP))
        self.calls.append(("assert", e.arg(0)))
        return site

    def on_report(self, e):
        self.calls.append(("app_error", e.arg(0), e.arg(1)))
        return 0

    def on_exit(self, e):
        self.calls.append(("exit", e.arg(0)))
        addr, value = self.exit_word
        self.machine.w32(addr, value)       # keep a tripped gate from looping
        return 1

    def on_done(self, e):
        self.calls.append(("done", e.mu.reg_read(UC_X86_REG_ECX)))
        return self.done_answers.pop(0)

    def on_sfile_close(self, e):
        self.calls.append(("sfile_close", e.arg(0)))
        return 0x1A2B                       # unused by the caller

    def on_finish(self, e):
        self.calls.append(("finish", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def on_release(self, e):
        self.calls.append(("release", e.mu.reg_read(UC_X86_REG_ECX), e.arg(0),
                           e.arg(1), e.arg(2), e.mu.reg_read(UC_X86_REG_EDX)))
        return 1                            # the helper's constant answer

    def on_wfsowait(self, e):
        self.calls.append(("wfsowait", e.arg(0), e.arg(1)))
        return (self.wfsowait_result, 2)


def prepare(machine, spec):
    """Lay out one case's memory; returns the rig state for it."""
    region = machine.alloc(REGION + 0x40)
    spec["_region"] = region
    spec["_resolved"] = resolve(spec)
    r = spec["_resolved"]
    base = r["base"]
    machine.w32(LIST_HEAD, r["chain_addrs"][0] if r["chain_addrs"] else 0)
    for index, addr in enumerate(r["chain_addrs"]):
        nxt = (r["chain_addrs"][index + 1]
               if index + 1 < len(r["chain_addrs"]) else 0)
        machine.w32(addr + 0x50, nxt)
    # the record's own link last: it overrides whatever the chain layout put there
    if not spec["null"]:
        machine.w32(base + 0x50, r["rec_next"])
    machine.w32(base + 4, BUF_PTR)
    machine.w32(base + 0x38, r["evptr"])
    machine.w32(r["evptr"], EV_HANDLE)
    machine.w32(base + 0x3C, spec["handle"])
    machine.w32(base + 0x48, spec["magic"])


def check(machine, rig, spec, claim=None):
    prepare(machine, spec)
    r = spec["_resolved"]
    want_events, expect = plan(spec, claim=claim)
    rig.calls.clear()
    rig.done_answers = list(spec["done_answers"])
    rig.exit_word = (r["base"] + 0x48, spec.get("exit_patch") or MAGIC_OK)
    rig.wfsowait_result = spec.get("wfsowait_result", 0)

    machine.call(FUNC, ecx=r["base"], limit=100_000)

    diffs = []
    got = [tuple(call) for call in rig.calls]
    if len(got) != len(want_events):
        diffs.append(f"calls: got {got}, model says {want_events}")
    else:
        for index, (g, w) in enumerate(zip(got, want_events)):
            if g != w:
                diffs.append(f"call {index}: got {g}, model says {w}")
    for addr, value in sorted(expect.items()):
        actual = machine.r32(addr)
        if actual != value & M32:
            diffs.append(f"[{addr:#010x}]: got {actual:#010x}, want {value & M32:#010x}")
    got_esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if got_esp != BASE_SP:
        diffs.append(f"stack pointer after return: got {got_esp:#010x}, want {BASE_SP:#010x}")
    if diffs:
        raise CaseFailure(f"{claim or 'model'}: " + "; ".join(diffs))


def run_case(rig, spec, label, claim=None):
    try:
        check(rig.machine, rig, spec, claim=claim)
    except (CaseFailure, SystemExit, RuntimeError) as e:
        return f"case ({label}): {e}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=0x40AB00)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)

    def compare(seed, count, claim=None):
        rng = random.Random(seed)
        for number in range(max(count, len(FIXED))):
            if number < len(FIXED):
                _name, spec, label = FIXED[number]
            else:
                spec = random_case(rng)
                roles = "+".join(spec["chain"]) or "listless"
                label = (f"random magic={spec['magic']:#x} handle={spec['handle']:#x} "
                         f"chain=[{roles}] null={spec['null']}")
            failed = run_case(rig, spec, label, claim=claim)
            if failed:
                return f"case {number}: {failed}"
        return None

    total = max(args.count, len(FIXED))
    difference = compare(args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {total} calls of FUN_{FUNC:08x} async_data_release")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = compare(args.seed, args.count, claim=claim)
            if not caught:
                raise SystemExit(f"FAIL mutation {claim} not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()