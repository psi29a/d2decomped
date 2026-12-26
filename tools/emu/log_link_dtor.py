# SPDX-License-Identifier: GPL-3.0-or-later
r"""log_link_dtor against game.exe (FUN_0040faa0).

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u log_link_dtor.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 0040faa0

FUN_0040faa0 (log_link_dtor, the destructor sibling of log_link_ctor_a/b: it
detaches a two-dword link's head and zeroes the link) takes `__thiscall`
(ECX = the link), no stack words, plain RET - chat-ignorelist.md has FUN_0040fe60
running it before freeing the object, and log-manager.md names it the list's
destructor under an unwind frame. Flow from the disassembly (0x40faa0..0x40fb42):

- An MSVC SEH frame goes up (handler 0x6c9c78, cookie [0x749de0] ^ EBP) and
  comes back down: fs:[0] is restored to the previous value.
- One idiom run over the link (the FUN_0040f820 shape, node_detach): with
  H = [this+0] null it leaves the link words as they are; otherwise slot = ~T
  when T = [this+4] is negative, else slot = T + this - [H+4], then [slot] = H,
  [H+4] = T (the node's back-link field is overwritten with the tag word), and
  both link words go to 0. The second copy of the idiom in the frame is dead:
  the first run already zeroed [this+0].
- The final EAX keeps H on the run path and is EBP - 0xc (the record address)
  on the empty one; the final ECX is the SEH cookie word popped from the frame
  - both deterministic for this fixed-stack harness.

Nothing is hooked: game.exe does the whole job with direct memory reads and
writes, so every case builds its link, node and slot target inside one fresh
block and the observables are those words read back after the call, fs:[0],
the frame words left on the stack (handler 0x6c9c78 and the saved fs value),
and the final EAX/ECX/EIP/ESP. The tag word is chosen so both branch shapes
land the slot write inside the block: T = shift + [H+4] puts the slot at
this + shift for the non-negative branch, and T = ~(this + shift) for the
negative one. Ten mutants - `empty_list_zeroed`, `node_backlink_kept`,
`slot_not_written`, `this_head_kept`, `tag_word_kept`, `sign_check_inverted`,
`empty_answer_zero`, `answer_not_head`, `cookie_ecx_stale` and
`sentinel_clobbered` - each diverge on a fixed case (the self-check proves it)
and are caught at the default count and at `--count 1`. Checks game.exe only:
log-manager.md lists this family as having no d2d counterpart.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x40FAA0                 # log_link_dtor: __thiscall, no stack words, plain RET
G_COOKIE = 0x749DE0             # the SEH cookie word; each case presets it
SEH_HANDLER = 0x6C9C78          # the registration record's handler field

MASK = 0xFFFFFFFF
SENTINEL = 0x5A5A5A5A           # words that must survive untouched
BLOCK_SIZE = 0x50               # link at +0, node at +0x10, slot targets past it
NODE_OFF = 0x10                 # the node struct inside the block
CALL_LIMIT = 2000               # no loops and nothing hooked; slack only

# call() with no arguments leaves RET_MAGIC below an empty frame: PUSH EBP then
# puts EBP eight bytes under the stack top, so both answers are fixed offsets.
FRAME_TOP = emu.STACK + emu.STACK_SIZE - 0x1000
EBP_VALUE = FRAME_TOP - 8       # the function's own EBP once it pushed it


class CaseFailure(Exception):
    pass


def build(machine, case):
    """The link, its node and the slot target in one fresh block; returns the
    addresses the model predicts against. An empty link keeps its words, so its
    tag field holds a value that must come back unchanged."""
    base = machine.alloc(BLOCK_SIZE)
    machine.w32(base + 0x08, SENTINEL)
    machine.w32(base + 0x0C, SENTINEL)
    machine.w32(base + 0x40, SENTINEL)
    empty = case["head"] is None
    shift = case["shift"]
    slot_addr = base + shift
    machine.w32(slot_addr, SENTINEL)
    tag = ((shift + case["b_field"]) & MASK if not empty and not case["not_branch"]
           else (~(base + shift)) & MASK)
    machine.w32(base + 0x00, 0 if empty else base + NODE_OFF)
    machine.w32(base + 0x04, case["b_field"] & MASK if empty else tag)
    if not empty:
        machine.w32(base + NODE_OFF + 0x04, case["b_field"] & MASK)
    return {"base": base, "empty": empty, "tag": tag, "slot": slot_addr}


def model(case, mutation=None):
    """The words game.exe must leave behind and the final registers; a claim
    bends this prediction. The addresses come from build() via the enriched case."""
    base = case["this"]
    empty = case["head"] is None
    node_word = base + NODE_OFF
    tag = case["tag"]
    want = {"h0": 0, "h4": case["b_field"] & MASK, "slot": SENTINEL,
            "sent8": SENTINEL, "sentc": SENTINEL, "sent40": SENTINEL}
    if mutation == "empty_list_zeroed" and empty:
        want["h4"] = 0
    eax = (EBP_VALUE - 0xC) if empty else node_word     # H survives in EAX on the run path
    ecx = (case["cookie"] ^ EBP_VALUE) & MASK           # the popped cookie word

    if not empty:
        want["h4"] = 0
        want["slot"] = node_word
        want["node4"] = tag                             # the writeback overwrites it
        if mutation == "node_backlink_kept":
            want["node4"] = case["b_field"] & MASK
        elif mutation == "slot_not_written":
            want["slot"] = SENTINEL
        elif mutation == "this_head_kept":
            want["h0"] = node_word
        elif mutation == "tag_word_kept":
            want["h4"] = tag
        elif mutation == "sign_check_inverted":
            # the model reads the sign the wrong way: the slot write it expects
            # lands on ~T (or T + this - [H+4]), leaving the real slot word alone
            want["slot"] = SENTINEL
        elif mutation == "sentinel_clobbered":
            want["sent8"] = node_word
    if mutation == "empty_answer_zero" and empty:
        eax = 0
    if mutation == "answer_not_head" and not empty:
        eax = case["b_field"] & MASK
    if mutation == "cookie_ecx_stale":
        ecx = base                                      # the incoming ECX, never popped
    return want, eax & MASK, ecx


def fixed_cases():
    """The empty link, both slot branches with distinct words, and a second run
    shape so no mutant leans on one allocation."""
    return [
        {"head": None, "b_field": 0x2A, "shift": 0x30, "not_branch": False,
         "cookie": 0xFFFFFFFF},
        {"head": True, "b_field": 8, "shift": 0x30, "not_branch": False,
         "cookie": 0x12345678},
        {"head": True, "b_field": 0x77, "shift": 0x34, "not_branch": True,
         "cookie": 0xDEADBEEF},
        {"head": True, "b_field": 0xC0FFEE, "shift": 0x38, "not_branch": False,
         "cookie": 0x00FFFFFF},
    ]


def random_case(rng):
    not_branch = rng.random() < 0.5
    return {
        "head": None if rng.random() < 0.25 else True,
        # the direct intent needs (shift + b) to stay clear of bit 31, or the
        # game would take the ~T branch instead
        "b_field": (rng.choice([0, 1, 8, rng.getrandbits(32)]) if not_branch
                    else rng.choice([0, 1, 8, 0x1000])),
        "shift": rng.choice(range(0x20, 0x40, 4)),
        "not_branch": not_branch,
        "cookie": rng.choice([rng.getrandbits(32), 0xFFFFFFFF, 1]),
    }


def describe(case):
    return (f"head={'none' if case['head'] is None else 'node'} b={case['b_field'] & MASK:#x} "
            f"shift={case['shift']:#x} not={case['not_branch']}")


def verify(machine, case, mutation=None):
    """One real call against the model, or against a bent model when a claim is given."""
    blocks = build(machine, case)
    fs_base = machine.mu.reg_read(emu.UC_X86_REG_FS_BASE)
    fs_before = machine.r32(fs_base)
    machine.w32(G_COOKIE, case["cookie"] & MASK)
    enriched = dict(case, this=blocks["base"], tag=blocks["tag"])
    label = describe(case) + (f" [{mutation}]" if mutation else "")
    want, want_eax, want_ecx = model(enriched, mutation)

    eax = machine.call(FUNC, ecx=blocks["base"], limit=CALL_LIMIT)

    checks = [("this+0", machine.r32(blocks["base"]), want["h0"]),
              ("this+4", machine.r32(blocks["base"] + 0x04), want["h4"]),
              ("slot", machine.r32(blocks["slot"]), want["slot"]),
              ("sentinel this+8", machine.r32(blocks["base"] + 0x08), want["sent8"]),
              ("sentinel this+c", machine.r32(blocks["base"] + 0x0C), want["sentc"]),
              ("sentinel this+40", machine.r32(blocks["base"] + 0x40), want["sent40"])]
    if not blocks["empty"]:
        checks.append(("node+4", machine.r32(blocks["base"] + NODE_OFF + 0x04),
                       want["node4"]))
    for name, got, expected in checks:
        if got != (expected & MASK):
            raise CaseFailure(f"{label}: {name} is {got:#x},"
                              f" model says {expected & MASK:#x}")
    if eax != want_eax:
        raise CaseFailure(f"{label}: EAX {eax:#x}, model says {want_eax:#x}")
    ecx = machine.mu.reg_read(UC_X86_REG_ECX)
    if ecx != want_ecx:
        raise CaseFailure(f"{label}: ECX {ecx:#x}, the cookie word wants {want_ecx:#x}")
    if machine.r32(fs_base) != fs_before:
        raise CaseFailure(f"{label}: fs:[0] did not come back")
    # the frame is still on the stack: its handler and saved-fs words read back
    if machine.r32(FRAME_TOP - 0x10) != SEH_HANDLER:
        raise CaseFailure(f"{label}: the record's handler word moved")
    if machine.r32(FRAME_TOP - 0x14) != fs_before:
        raise CaseFailure(f"{label}: the saved fs word is not fs:[0]'s old value")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{label}: the call did not return")
    sp = machine.mu.reg_read(UC_X86_REG_ESP)
    if sp != FRAME_TOP:
        raise CaseFailure(f"{label}: ESP {sp:#x}, a plain RET wants {FRAME_TOP:#x}")


CLAIMS = (
    "empty_list_zeroed",
    "node_backlink_kept",
    "slot_not_written",
    "this_head_kept",
    "tag_word_kept",
    "sign_check_inverted",
    "empty_answer_zero",
    "answer_not_head",
    "cookie_ecx_stale",
    "sentinel_clobbered",
)


def main():
    parser = argparse.ArgumentParser(description="the two-dword link destructor")
    parser.add_argument("--exe", type=Path, required=True, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe
    if not exe.is_file():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    cases = fixed_cases() + [random_case(rng) for _ in range(args.count)]

    for number, case in enumerate(cases):
        try:
            verify(machine, case)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {describe(case)} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} log_link_dtor")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, case in enumerate(cases):
                try:
                    verify(machine, case, claim)
                except CaseFailure as err:
                    found = (number, describe(case), str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, _desc, note = found
            print(f"caught FUN_{FUNC:08x}.{claim} — case {number}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()