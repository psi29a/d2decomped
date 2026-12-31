#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00409b80: the pool's release of its empty blocks, run against game.exe.

    cd tools/emu && .venv/bin/python pool_release_empty.py \
        --exe /path/to/game.exe --mutation-check

Disassembly (0x00409b80..0x00409c61, `ret`, measured 2026-12-23). One stack word, a pool; a null
argument takes the global pool at `0x74f104`.

```asm
00409b83  MOV EAX,[EBP + 8] / MOV ESI,EAX ; TEST EAX,EAX -> ESI = 0x74f104 when null
00409b95  CMP DWORD PTR [ESI + 0x1c],0    ; the slot count, read signed
00409b99  JE 0x00409c5d                   ; zero: no call at all, straight to the epilogue
00409ba0  LEA EDI,[ESI + 4]               ; the pool's own section
00409ba7  CALL [0x6cc218]                 ; EnterCriticalSection(ESI + 4)
00409bad  CMP DWORD PTR [ESI + 0x1c],0    ; again, now signed
00409bb8  JLE 0x00409c55                  ; negative: leave that section and return
loop:                                     ; EBX = ESI + 0x20 + i * 0x30, i from 0
00409bc3  CALL [0x6cc218]                 ; EnterCriticalSection(EBX): the slot's own section
00409bc9  MOV EDI,[EBX + 0x28]            ; its block list head; a null head skips to the leave
          ; per node, while EDI is not null:
             CMP DWORD PTR [EDI + 8],0    ; a block still holding slots?
             EAX = [EDI + 0x10]           ; the next link, saved before anything moves
             JNE next                     ; in use: nothing touched, move on
             ECX = [EDI + 0xc]; if ECX then [ECX + 0x10] = EAX      ; prev -> next
             EAX = [EDI + 0x10]; if EAX then ECX = [EDI + 0xc]; [EAX + 0xc] = ECX   ; next -> prev
             CMP [EBX + 0x28],EDI; JNE keep_head; [EBX + 0x28] = EAX                 ; head fixup
             CMP [EBX + 0x2c],EDI; JNE keep_tail; [EBX + 0x2c] = ECX                 ; tail fixup
             ADD DWORD PTR [EBX + 0x24],-1                               ; the slot's block count
             PUSH EDI / CALL 0x00409490                  ; pool_block_remove, ESI still the pool
             MOV ECX,[EDI] / PUSH 0x8000 / PUSH 0 / PUSH ECX / CALL [0x6cc220]
                                                         ; VirtualFree(key, 0, MEM_RELEASE)
             PUSH EDI / CALL 0x00683fc0                  ; _free, cdecl: ADD ESP,4 after it
next:          EAX = [EBP - 4]; EDI = EAX; JNE per-node  ; the saved next link
00409c35  PUSH EBX / CALL [0x6cc214]     ; LeaveCriticalSection(EBX)
00409c3c..00409c4b  i += 1; EBX += 0x30; CMP i,[ESI + 0x1c]; JL loop
00409c51  MOV EDI,[EBP - 8]              ; the pool's section again
00409c55  PUSH EDI / CALL [0x6cc214]     ; LeaveCriticalSection(ESI + 4)
```

The walk over one slot's list keeps running after a release, and a block whose `+8` is nonzero stays
in place with its links untouched. The block count at the slot's `+0x24` only moves for blocks that
go. runtime-support.md:196 already reads `FUN_00409490`, which each released block goes to, and
src-frontier.md names this function `pool_release_empty`; what this adds is the order of the calls,
the two fixups, and the two exits a zero and a negative slot count take.

Every callee is hooked — the three imports through their slots, `pool_block_remove` (RET 4) and
`_free`, whose caller pops its own word — each with its own answer, so EAX at the exit names the
last call that ran. The observables are that log, the slot count/head/tail words, every block's four
fields, the pool's own `+0x1c`, two guards outside the pool and EAX.

# gaps-runs: 00409b80
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00409B80

DEFAULT_POOL = 0x0074F104                # the pool a null argument takes
POOL_COUNT = 0x1C                        # the slot count, read signed twice
SLOT_BASE = 0x20                         # the first slot; each is 0x30 bytes
SLOT_STRIDE = 0x30
SLOT_BLOCK_COUNT = 0x24                  # that slot's block count
SLOT_HEAD = 0x28
SLOT_TAIL = 0x2C
SLOT_ROOM = 8                                    # the slots a case lays out, plus slack for either side
POOL_SIZE = SLOT_BASE + SLOT_ROOM * SLOT_STRIDE + 0x40

NODE_DATA = 0x0                         # the key VirtualFree is given
NODE_IN_USE = 0x8                       # nonzero keeps the block
NODE_PREV = 0xC
NODE_NEXT = 0x10
NODE_SIZE = 0x40
NODE_STRIDE = 0x40

ENTER_SLOT = 0x6CC218                    # EnterCriticalSection, one pushed word
LEAVE_SLOT = 0x6CC214                    # LeaveCriticalSection, one pushed word
VIRTUAL_FREE_SLOT = 0x6CC220             # VirtualFree(key, 0, MEM_RELEASE): three words
BLOCK_REMOVE = 0x00409490                # pool_block_remove(block), RET 4
FREE = 0x00683FC0                        # _free: cdecl, its caller pops the word

ENTER_ANSWER = 0x1111_1111               # one answer per callee, so EAX names the last call
LEAVE_ANSWER = 0x2222_2222
VIRTUAL_FREE_ANSWER = 0x3333_3333
BLOCK_REMOVE_ANSWER = 0x4444_4444
FREE_ANSWER = 0x5555_5555

CALL_LIMIT = 200000

CLAIMS = (
    "zero_count_enters_the_section",
    "negative_count_walks_nothing_differently",
    "slot_stride_is_two_words",
    "slot_base_starts_one_word_early",
    "last_slot_skipped",
    "walk_stops_at_the_first_release",
    "in_use_test_inverted",
    "head_fixup_missing",
    "tail_fixup_missing",
    "prev_link_not_fixed",
    "next_link_not_fixed",
    "slot_count_not_dropped",
    "block_remove_skipped",
    "virtual_free_words_swapped",
    "free_gives_the_key_instead_of_the_block",
    "pool_section_never_left",
)


class CaseFailure(Exception):
    pass


def model(case, claim=None):
    """The call log, the words the pool and its blocks must hold at the exit, and EAX.

    The links are kept live: a released block's neighbours are rewritten as the walk goes on, so
    the block behind it reads the changed link when its own turn comes.
    """
    answers = {"enter": ENTER_ANSWER, "leave": LEAVE_ANSWER, "vfree": VIRTUAL_FREE_ANSWER,
               "remove": BLOCK_REMOVE_ANSWER, "free": FREE_ANSWER}
    log = []
    words = {}
    eax = [case["pool"] & 0xFFFFFFFF]        # MOV EAX,[EBP + 8] leaves it there when nothing runs

    def ask(name, args, key):
        """Record one call with its arguments and the answer that callee gives."""
        entry = (name,) + tuple(word & 0xFFFFFFFF for word in args) + (answers[key],)
        log.append(entry)
        eax[0] = entry[-1]

    def word(address, value):
        """Write one tracked word of the pool or a block."""
        words[address & 0xFFFFFFFF] = value & 0xFFFFFFFF

    def read(address):
        """One tracked word as it stands at that point of the walk."""
        return words[address & 0xFFFFFFFF]

    for slot in case["slots"]:
        for block in slot["blocks"]:
            address = block["address"] & 0xFFFFFFFF
            word(address + NODE_DATA, block["data"])
            word(address + NODE_IN_USE, block["in_use"])
            word(address + NODE_PREV, block["prev"])
            word(address + NODE_NEXT, block["next"])
    word(case["pool"] + POOL_COUNT, case["count"])

    count = case["count"]
    if count != 0 or claim == "zero_count_enters_the_section":
        ask("enter", (case["pool"] + 4,), "enter")
        # the loop runs once per unit of the pool's own count, not once per laid-out slot
        limit = abs(count) if claim == "negative_count_walks_nothing_differently" else count
        slots = case["slots"][:limit] if limit > 0 else []
        if claim == "last_slot_skipped":
            slots = slots[:-1]

        stride = 0x28 if claim == "slot_stride_is_two_words" else SLOT_STRIDE
        offset = SLOT_BASE - SLOT_STRIDE if claim == "slot_base_starts_one_word_early" else SLOT_BASE
        for index, slot in enumerate(slots):
            base = case["pool"] + offset + index * stride
            ask("enter", (base,), "enter")
            blocks = slot["blocks"]
            head = (blocks[0]["address"] & 0xFFFFFFFF) if blocks else 0        # the slot's own words, not a block's
            tail = (blocks[-1]["address"] & 0xFFFFFFFF) if blocks else 0
            held = len(blocks)
            for block in blocks:
                address = block["address"] & 0xFFFFFFFF
                next_address = read(address + NODE_NEXT)
                previous = read(address + NODE_PREV)
                releases = (read(address + NODE_IN_USE) & 0xFFFFFFFF) == 0
                if claim == "in_use_test_inverted":
                    releases = not releases
                if releases:
                    if previous and claim != "prev_link_not_fixed":
                        word(previous + NODE_NEXT, next_address)
                    if next_address and claim != "next_link_not_fixed":
                        word(next_address + NODE_PREV, previous)
                    if head == address and claim != "head_fixup_missing":
                        head = next_address
                    if tail == address and claim != "tail_fixup_missing":
                        tail = previous
                    if claim != "slot_count_not_dropped":
                        held -= 1
                    if claim != "block_remove_skipped":
                        ask("remove", (address,), "remove")
                    data = read(address + NODE_DATA)
                    free_args = (data, 0x8000, 0) if claim == "virtual_free_words_swapped" else (data, 0, 0x8000)
                    ask("vfree", free_args, "vfree")
                    freed = data if claim == "free_gives_the_key_instead_of_the_block" else address
                    ask("free", (freed,), "free")
                if releases and claim == "walk_stops_at_the_first_release":
                    break
            word(base + SLOT_BLOCK_COUNT, held)
            word(base + SLOT_HEAD, head)
            word(base + SLOT_TAIL, tail)
            ask("leave", (base,), "leave")

        if claim != "pool_section_never_left":
            ask("leave", (case["pool"] + 4,), "leave")
    return log, words, eax[0]


def install(machine, state):
    """Answer the three imports and the two calls with this case's own numbers."""

    def note(name, args, answer):
        """Append one recorded call with its arguments and answer as words."""
        entry = (name,) + tuple(word & 0xFFFFFFFF for word in args) + (answer,)
        state["log"].append(entry)
        return answer

    def on_enter(callee):
        """EnterCriticalSection takes the section's address in its one stack word."""
        return (note("enter", (callee.arg(0),), ENTER_ANSWER), 1)

    def on_leave(callee):
        """LeaveCriticalSection does the same."""
        return (note("leave", (callee.arg(0),), LEAVE_ANSWER), 1)

    def on_virtual_free(callee):
        """VirtualFree's three words: the key, a size and MEM_RELEASE."""
        args = (callee.arg(0), callee.arg(1), callee.arg(2))
        return (note("vfree", args, VIRTUAL_FREE_ANSWER), 3)

    machine.slots[machine.r32(ENTER_SLOT)] = ("enter", on_enter)
    machine.slots[machine.r32(LEAVE_SLOT)] = ("leave", on_leave)
    machine.slots[machine.r32(VIRTUAL_FREE_SLOT)] = ("vfree", on_virtual_free)

    def on_block_remove(callee):
        """pool_block_remove takes the block; its caller pushed one word and it pops it."""
        return note("remove", (callee.arg(0),), BLOCK_REMOVE_ANSWER)

    machine.hook(BLOCK_REMOVE, on_block_remove, 1)

    def on_free(callee):
        """_free is cdecl here: the call site pops its own word after this one answers."""
        sp = callee.mu.reg_read(UC_X86_REG_ESP)
        return note("free", (callee.r32(sp + 4),), FREE_ANSWER)

    machine.hook(FREE, on_free, 0)


def fixed_cases():
    """A zero and a negative slot count, empty slots, and lists released at each end."""
    def block(in_use, data=0x1000):
        """One scripted block: its address comes from the layout."""
        return {"address": 0, "in_use": in_use, "data": data}

    def slot(*blocks):
        """One scripted slot of the pool."""
        return {"blocks": list(blocks)}

    base = {"count": 1, "pool": 0}
    cases = [
        dict(base, count=0, slots=[slot()]),                                             # no call at all
        dict(base, count=-1, slots=[]),                                                  # enter, then leave
        dict(base, count=-3, slots=[slot(block(0), block(1))]),                           # a negative count
        dict(base, slots=[slot()]),                                                      # an empty slot's list
        dict(base, slots=[slot(block(1))]),                                              # its only block in use
        dict(base, slots=[slot(block(1), block(0))]),                                    # released at the tail
        dict(base, slots=[slot(block(0), block(1))]),                                    # released at the head
        dict(base, slots=[slot(block(0), block(0))]),                                    # both ends of one list
        dict(base, count=2, slots=[slot(block(0), block(1)), slot(block(1), block(0))]),  # two slots
    ]
    return cases


def random_cases(count, seed):
    """Random slot counts and per-slot lists with blocks in use and out of it."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        size = rng.randrange(0, 5)
        slots = [{"blocks": [{"address": 0, "in_use": rng.choice([0, 0, 1, rng.randrange(4)]),
                              "data": rng.choice([0x1000, rng.randrange(0x4000)])}
                             for _ in range(rng.randrange(0, 4))]} for _ in range(size)]
        if size and rng.random() < 0.3:            # slots past the count the sweep visits
            slots += [{"blocks": []} for _ in range(rng.randrange(1, 3))]
        cases.append({"count": rng.choice([size, size, size, -1, -2]), "pool": 0, "slots": slots})
    return cases


def prepare(machine, case):
    """Lay the pool out: its count, each slot's words and every block's links."""
    room = max(len(case["slots"]), abs(case["count"])) * SLOT_STRIDE + 0x40
    pool = (machine.alloc(room + 0x80) + 0x40) & 0xFFFFFFFF     # slack either side: the mutants read below it
    machine.w32(pool + POOL_COUNT, case["count"])
    case["pool"] = pool
    for index, slot in enumerate(case["slots"]):
        base = (pool + SLOT_BASE + index * SLOT_STRIDE) & 0xFFFFFFFF
        slot["base"] = base
        addresses = [machine.alloc(NODE_SIZE) for _ in slot["blocks"]]
        for position, (block, address) in enumerate(zip(slot["blocks"], addresses)):
            block["address"] = address
            block["prev"] = addresses[position - 1] if position else 0
            block["next"] = addresses[position + 1] if position + 1 < len(addresses) else 0
            machine.w32(address + NODE_DATA, block["data"])
            machine.w32(address + NODE_IN_USE, block["in_use"])
            machine.w32(address + NODE_PREV, block["prev"])
            machine.w32(address + NODE_NEXT, block["next"])
        machine.w32(base + SLOT_BLOCK_COUNT, len(slot["blocks"]))
        machine.w32(base + SLOT_HEAD, addresses[0] if addresses else 0)
        machine.w32(base + SLOT_TAIL, addresses[-1] if addresses else 0)
    return pool


def verify(machine, state, case, claim=None):
    """Run one case and diff its call log, the pool's words, its blocks and EAX."""
    prepare(machine, case)
    guards = [machine.alloc(4) for _ in range(2)]
    for guard, value in zip(guards, (0xA5A5_A5A5, 0x5A5A_5A5A)):
        machine.w32(guard, value)
    state["log"].clear()
    eax = machine.call(FUNC, case["pool"], limit=CALL_LIMIT)

    want_log, want_words, want_eax = model(case, claim)
    diffs = []
    if state["log"] != want_log:
        for index, (got, want) in enumerate(zip(state["log"], want_log)):
            if got != want:
                diffs.append(f"call {index}: {got} want {want}")
                break
        else:
            diffs.append(f"log has {len(state['log'])} calls, the model wants {len(want_log)}")
    for address, want in want_words.items():
        got = machine.r32(address)
        if got != (want & 0xFFFFFFFF):
            diffs.append(f"word at {address:#x}: {got:#x} want {want & 0xFFFFFFFF:#x}")
            break
    for guard, value in zip(guards, (0xA5A5_A5A5, 0x5A5A_5A5A)):
        if machine.r32(guard) != value:
            diffs.append(f"guard at {guard:#x}: {machine.r32(guard):#x} want {value:#x}")
    if eax != want_eax:
        diffs.append(f"eax={eax:#x} want {want_eax:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def run_suite(machine, state, cases, claim=None):
    for index, case in enumerate(cases):
        try:
            verify(machine, state, case, claim)
        except CaseFailure as failure:
            raise CaseFailure(f"{failure} [case {index}, count {case['count']}]") from None


def main():
    """Install the hooks, run the cases and the planted-defect check."""
    parser = argparse.ArgumentParser(description="Oracle for FUN_00409b80 (pool_release_empty)")
    parser.add_argument("--exe", required=True, help="path to stock 1.14d Game.exe")
    parser.add_argument("--count", type=int, default=40, help="minimum total cases to run")
    parser.add_argument("--seed", type=int, default=20261223, help="PRNG seed")
    parser.add_argument("--mutation-check", action="store_true", help="verify planted model bugs fail")
    args = parser.parse_args()

    digest = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected exe sha256: {digest}")

    machine = emu.Emu(args.exe)
    state = {"log": []}
    install(machine, state)
    cases = random_cases(args.count, args.seed)
    run_suite(machine, state, cases)
    print(f"FUN_00409b80 (pool_release_empty): {len(cases)} cases ok")

    if args.mutation_check:
        escaped = []
        for claim in CLAIMS:
            try:
                run_suite(machine, state, cases, claim=claim)
            except CaseFailure:
                print(f"  mutation {claim}: caught")
            else:
                print(f"  mutation {claim}: ESCAPED")
                escaped.append(claim)
        if escaped:
            raise SystemExit(f"escaped mutations: {', '.join(escaped)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())