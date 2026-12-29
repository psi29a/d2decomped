# SPDX-License-Identifier: GPL-3.0-or-later
r"""sfile_record_linker against game.exe (FUN_00417d80).

    cd tools/emu && .venv/bin/python sfile_record_linker.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00417d80

FUN_00417d80 (161 bytes, `0x417d80..0x417e1e`, three stack words popped with
`RET 0xc`, the list object in ECX) is the second copy of the intrusive-list
linker storm-file.md:65-71 documents. It is the same code as sfile_list_linker
(`FUN_00417b80`, traced 2026-12-18) over the same three pieces; the one caller is
the audio-stream record constructor `audio_stream_record_ctor` (`FUN_00419700`)
at `0x419745`: it allocates the record, zeroes its two link words and pushes
(the new record or 0, 0, 0), so this copy is only ever reached with mode word 0
and a null anchor, which is the generic splice.

## The three pieces

- the unlink block (`0x417d8b..0x417dbc`), gated on [N].NEXT being non-zero, N
  being the first word or, when it is zero, the head slot ECX+4: the decoded
  predecessor slot takes N's successor; the code then re-reads N's two words and
  gives the successor's +4 the raw BEFORE word; N's own words are cleared.
- the mode-1 splice (a2 - 1 == 0, from `0x417dc1`): D is the anchor word or the
  head slot; N.NEXT := D and N.BEFORE := [D].BEFORE (T). U is the list object's
  first word, read as ESI before ECX is overwritten with T, so the write target
  is T + U when U is not negative, T + D - F.BEFORE with F = [D] when U is, and
  ~T when T is negative.
  The node word goes there, then [D].BEFORE takes the raw first word — zero when
  it was NULL.
- the generic splice (any other a2, from `0x417dd3`): S = [D]; N.NEXT := S and
  N.BEFORE := [S].BEFORE, so N lands between D and S; [S].BEFORE takes the raw
  first word and [D] takes N.

EAX leaves holding N on every path; the function calls nothing.

## Oracle

No hooks: the model replays the three pieces over the dwords the call sees and
compares every dword of the list object and the arena, plus EAX and ESP (the
constant `RET 0xc` answer). Ten fixed cases cover the empty-head complement path,
the append after a record, an insert before a mid-list node, the generic splice
the audio-stream constructor makes, an arithmetic-path unlink followed by the
mode-1 splice, the null-record call that unlinks the head itself and writes
through zero, the negative-U bias path, a complement-path unlink combined with a
generic splice, the null-record generic self-splice and a positive U. Random
cases re-roll the inputs; a strict replay rejects any draw whose reads or
computed write targets leave the tracked words. Ten planted defects —
`null_uses_object_base`, `null_head_unlink_skipped`, `decode_paths_swapped`,
`negative_before_not_decoded`, `target_drops_succ_field`,
`succ_takes_decoded_before`, `mode_check_off_by_one`, `generic_ignores_anchor`,
`offset_bias_skipped` and `final_store_writes_n` — diverge on a fixed case, so
each is caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn import UC_PROT_ALL
from unicorn.x86_const import UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x417D80           # sfile_record_linker: (record, mode word, anchor); RET 0xc
NEXT_FIELD = 0x0          # the node after this one
BEFORE_FIELD = 0x4        # the encoded predecessor word of this one
LIMIT = 200
MASK = 0xFFFFFFFF
ESP_AFTER_RET = emu.STACK + emu.STACK_SIZE - 0x1000     # RET 0xc answer, constant


def wrap32(value):
    return value & MASK


def s32(value):
    return value - 0x100000000 if value >= 0x80000000 else value


class CaseFailure(Exception):
    pass


def replay(get, put, ecx, a1, a2, a3, claim=None):
    """The faithful transcription of 0x417d80..0x417e1e over one word store."""
    head = wrap32(ecx + 4)
    node = head if (a1 == 0 or claim == "null_uses_object_base") else a1

    # the unlink block, gated on the successor word of N being non-zero
    successor = get(node)
    decoded = None
    if successor != 0 and not (claim == "null_head_unlink_skipped" and a1 == 0):
        before = s32(get(node + BEFORE_FIELD))
        negative = before < 0
        if claim == "decode_paths_swapped":
            negative = not negative
        if negative:
            decoded = (before & MASK) if claim == "negative_before_not_decoded" else wrap32(~before)
        else:
            decoded = wrap32(before + node - get(successor + BEFORE_FIELD))
            if claim == "target_drops_succ_field":
                decoded = wrap32(before + node)
        put(decoded, successor)
        # the code re-reads both words after that store and gives them back raw
        second = get(node)
        second_word = get(node + BEFORE_FIELD)
        put(second + BEFORE_FIELD, decoded if claim == "succ_takes_decoded_before" else second_word)
        put(node, 0)
        put(node + BEFORE_FIELD, 0)

    anchor = head if (claim == "generic_ignores_anchor" or a3 == 0) else a3
    mode_one = ((a2 - 1) & MASK) == 0
    if claim == "mode_check_off_by_one":
        mode_one = (a2 & MASK) == 0

    if mode_one:
        put(node, anchor)
        t = get(anchor + BEFORE_FIELD)
        put(node + BEFORE_FIELD, t)
        u = s32(get(ecx))                            # U: the object's first word, read before ECX holds T
        if t >= 0x80000000:                          # negative T: ~T, U ignored
            write_at = wrap32(~t)
        elif u < 0 and claim != "offset_bias_skipped":
            f = get(anchor)                          # F = [D], read only on this path
            write_at = wrap32(t + anchor - get(f + BEFORE_FIELD))
        else:
            write_at = wrap32(t + u)
        put(write_at, node)
        put(anchor + BEFORE_FIELD, a1 & MASK if claim != "final_store_writes_n" else node)
    else:
        s = get(anchor)
        put(node, s)
        put(node + BEFORE_FIELD, get(s + BEFORE_FIELD))
        put(s + BEFORE_FIELD, a1 & MASK if claim != "final_store_writes_n" else node)
        put(anchor, node)
    return node


def strict_replay(words, track_set, ecx, a1, a2, a3, claim=None):
    """Replay over a candidate word dict; a read miss or an out-of-track write
    raises CaseFailure so the random draw can be rejected."""
    work = dict(words)                            # a working copy: each write is read back
    writes = {}

    def get(addr):
        return work[addr]                         # KeyError marks an untracked read

    def put(addr, value):
        if addr not in track_set:
            raise CaseFailure(f"write at {addr:#x} leaves the tracked words")
        work[addr] = wrap32(value)
        writes[addr] = work[addr]

    node = replay(get, put, ecx, a1, a2, a3, claim=claim)
    return node, writes


ARENA_WORDS = 0x400        # the node arena; the mode-1 write target T + U lands inside it


def fresh(machine):
    """A list object (head slot at +4), an arena for nodes and scratch words,
    and the full tracked word dict pre-seeded with zeros."""
    obj = machine.alloc(0x20)
    arena = machine.alloc(ARENA_WORDS)
    slots = [arena + 8 * i for i in range(16)]
    head = wrap32(obj + 4)
    track = ({wrap32(obj + 4 * i) for i in range(8)}
             | {wrap32(arena + 4 * i) for i in range(ARENA_WORDS // 4)})
    words = dict.fromkeys(track, 0)
    # the production shape of an empty list: the head's NEXT word points at itself
    # and its BEFORE word carries the ~head complement the constructor stores
    words[head] = head
    words[wrap32(head + BEFORE_FIELD)] = wrap32(~head)
    return obj, arena, slots, head, words, track


def insert_via_model(words, track_set, obj, a1, a2, a3):
    """One more linker call replayed over the candidate words (history builder)."""
    node, writes = strict_replay(words, track_set, obj, a1, a2, a3)
    words.update(writes)
    return node


def two_records(machine):
    """The state two mode-1 insertions leave: the head points at the first record
    and its BEFORE word tracks the newest one (storm-file.md's newest-first list).
    Built by hand: on an empty list the first insertion's write target is the head's
    own BEFORE slot, so a second modelled insertion would clear it and send the next
    write through address 0."""
    obj, arena, slots, head, words, track = fresh(machine)
    first, second = slots[0], slots[1]
    words[head] = first                                  # the head's NEXT reaches the first record
    words[wrap32(head + BEFORE_FIELD)] = second          # its BEFORE tracks the newest one
    words[first + NEXT_FIELD] = second
    words[first + BEFORE_FIELD] = wrap32(~head)          # the complement stands for the head
    words[second + NEXT_FIELD] = head
    words[second + BEFORE_FIELD] = wrap32(second + head - first - wrap32(~head))
    return obj, arena, slots, head, words, track


def cfg_of(obj, arena, slots, words, final, label):
    return dict(obj=obj, arena=arena, slots=slots, words=dict(words), final=final,
                track_set=set(words), label=label)


FIXED = []


def _empty_head_complement_path(machine, seed):
    del seed                                      # fixed cases are deterministic by hand
    obj, arena, slots, head, words, track = fresh(machine)
    return cfg_of(obj, arena, slots, words, (slots[0], 1, 0), "empty-head complement path")


def _append_after_first_record(machine, seed):
    del seed
    obj, arena, slots, head, words, track = two_records(machine)
    # T is the head's BEFORE word and U is the object's first word, zero here, so
    # the write lands at T; pick T as an arena word
    words[wrap32(head + BEFORE_FIELD)] = wrap32(arena + 0x80)
    return cfg_of(obj, arena, slots, words, (slots[2], 1, 0), "append after first record")


def _insert_before_mid_node(machine, seed):
    del seed
    obj, arena, slots, head, words, track = two_records(machine)
    # the anchor is the first record mid-list and its BEFORE word is the ~head
    # complement, so T is negative and the write goes to ~T with U ignored
    return cfg_of(obj, arena, slots, words, (slots[2], 1, slots[0]), "insert before mid node")


def _audio_stream_ctor_splice(machine, seed):
    del seed
    obj, arena, slots, head, words, track = two_records(machine)
    # what audio_stream_record_ctor passes: a fresh record, mode word 0, no anchor
    return cfg_of(obj, arena, slots, words, (slots[2], 0, 0), "audio-stream ctor splice")


def _arith_unlink_then_head_insert(machine, seed):
    del seed
    obj, arena, slots, head, words, track = fresh(machine)
    node, successor = slots[0], slots[1]
    target = wrap32(arena + 0x100)                # a tracked scratch word
    words[node + NEXT_FIELD] = successor
    words[successor + BEFORE_FIELD] = 0x20        # the succ word the decode subtracts
    # an arithmetic-path BEFORE word: decoded minus the succ word, it lands below the target
    words[node + BEFORE_FIELD] = wrap32(target - node - 0x20)
    return cfg_of(obj, arena, slots, words, (node, 1, 0), "arith unlink then head insert")


def _null_record_unlinks_head(machine, seed):
    del seed
    obj, arena, slots, head, words, track = two_records(machine)
    # a1 = 0: N is the head slot itself and its non-zero successor fires the unlink
    # block on the head, which clears the head's words and hands the first record's
    # BEFORE word the decoded slot; the splice then runs on the cleared head
    return cfg_of(obj, arena, slots, words, (0, 1, 0), "null record unlinks head")


def _negative_u_bias_path(machine, seed):
    del seed
    obj, arena, slots, head, words, track = fresh(machine)
    node = slots[0]
    target = wrap32(arena + 0x180)                # tracked: the bias write lands here
    f_slot = slots[5]                             # F reads this word on the bias path
    t = wrap32(target - head + words[f_slot + BEFORE_FIELD])
    if s32(t) < 0:
        raise CaseFailure("negative-U case needs a positive T")
    words[head] = f_slot                          # [D] must be a real word to read F from
    words[wrap32(head + BEFORE_FIELD)] = t
    words[obj] = wrap32(-8)                       # the object's own word, unused by this copy
    return cfg_of(obj, arena, slots, words, (node, 1, 0), "negative-U bias path")


def _complement_unlink_generic_splice(machine, seed):
    del seed
    obj, arena, slots, head, words, track = two_records(machine)
    # the first record's BEFORE word is the ~head complement: the NOT path fires,
    # then a generic splice re-links it after the second record
    return cfg_of(obj, arena, slots, words, (slots[0], 3, slots[1]), "complement unlink + generic")


def _null_record_generic_self_splice(machine, seed):
    del seed
    obj, arena, slots, head, words, track = two_records(machine)
    # a1 = 0 with the head already unlinked: N is the head slot, its successor is
    # zero so the unlink block skips, and the generic splice runs on the head itself
    # with S = [D] = 0, reading S's BEFORE word through address 4
    words[head] = 0
    return cfg_of(obj, arena, slots, words, (0, 2, 0), "null record generic self-splice")


def _positive_u_arithmetic_path(machine, seed):
    del seed
    obj, arena, slots, head, words, track = fresh(machine)
    target = wrap32(arena + 0x140)
    words[head] = 0x40                            # the head's NEXT word, read as F on the bias path
    words[wrap32(head + BEFORE_FIELD)] = wrap32(target - 0x80)   # T + U lands on the scratch word
    return cfg_of(obj, arena, slots, words, (slots[0], 1, 0), "positive-U arithmetic path")


for _builder in (_empty_head_complement_path, _append_after_first_record,
                 _insert_before_mid_node, _audio_stream_ctor_splice,
                 _arith_unlink_then_head_insert, _null_record_unlinks_head,
                 _negative_u_bias_path, _complement_unlink_generic_splice,
                 _null_record_generic_self_splice, _positive_u_arithmetic_path):
    FIXED.append((_builder.__name__.lstrip("_"), _builder))

CLAIMS = ("null_uses_object_base", "null_head_unlink_skipped", "decode_paths_swapped",
          "negative_before_not_decoded", "target_drops_succ_field",
          "succ_takes_decoded_before", "mode_check_off_by_one", "generic_ignores_anchor",
          "offset_bias_skipped", "final_store_writes_n")


def random_case(machine, rng):
    """A drawn case over valid link states; the strict replay rejects bad draws."""
    for _ in range(400):
        obj, arena, slots, head, words, track = fresh(machine)
        words[obj] = rng.choice((0, rng.randrange(1 << 31), (1 << 31) + rng.randrange(1 << 31)))
        a2 = rng.choice((1, 1, 1, 1, 0, 2, 3, 0x7FFFFFFF))
        a1 = 0 if rng.random() < 0.2 else rng.choice(slots)
        a3 = rng.choice(slots + [head, head, 0])
        words[head] = rng.choice(slots + [head, head])
        words[wrap32(head + BEFORE_FIELD)] = rng.choice(
            [wrap32(~head)] + slots + [rng.randrange(1 << 30)])
        if a1 != 0 and rng.random() < 0.5:
            successor = rng.choice([x for x in slots if x != a1])
            words[a1 + NEXT_FIELD] = successor
            target = rng.choice(slots + [head, wrap32(arena + (rng.randrange(ARENA_WORDS - 8) & ~3))])
            if rng.random() < 0.5:                 # the complement path
                words[a1 + BEFORE_FIELD] = wrap32(~target)
            else:                                  # the arithmetic path
                p = wrap32(target - a1 + words[successor + BEFORE_FIELD])
                if s32(p) >= 0:
                    words[a1 + BEFORE_FIELD] = p
        try:
            strict_replay(words, track, obj, a1, a2, a3)
        except (KeyError, CaseFailure):
            continue
        return cfg_of(obj, arena, slots, words, (a1, a2, a3), f"random a2={a2:#x}")
    raise CaseFailure("random_case drew no valid state in 400 tries")


def verify(machine, cfg, claim=None):
    for addr, value in cfg["words"].items():
        machine.w32(addr, value)
    snapshot = {addr: machine.r32(addr) for addr in sorted(cfg["track_set"])}

    expected = dict(snapshot)
    for addr in range(0, 0x1000, 4):               # the low page stays readable: a null
        expected[addr] = machine.r32(addr)         # record reads and writes through it

    def get(addr):
        try:
            return expected[addr]
        except KeyError:
            raise CaseFailure(f"read at {addr:#x} leaves the tracked words") from None

    def put(addr, value):
        expected[addr] = wrap32(value)

    a1, a2, a3 = cfg["final"]
    want_node = replay(get, put, cfg["obj"], a1, a2, a3, claim=claim)

    eax = machine.call(FUNC, a1, a2, a3, ecx=cfg["obj"], limit=LIMIT)
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if eax != want_node:
        raise CaseFailure(f"EAX {eax:#x}, expected node {want_node:#x}")
    if esp != ESP_AFTER_RET:
        raise CaseFailure(f"ESP {esp:#x}, expected {ESP_AFTER_RET:#x}")
    for addr, want in expected.items():
        got = machine.r32(addr)
        if got != want:
            raise CaseFailure(f"[{addr:#x}] is {got:#010x}, expected {want:#010x}")


def run_case(machine, cfg, claim=None):
    try:
        verify(machine, cfg, claim=claim)
    except CaseFailure as err:
        raise SystemExit(f"case failed ({cfg['label']}): {err}") from None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe under the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be at least 1; the fixed cases run regardless")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    # the null-record paths read and write through address 0; keep that page mapped
    machine.mu.mem_map(0, 0x1000, UC_PROT_ALL)

    def compare(seed, count, claim=None):
        rng = random.Random(seed)
        for number in range(max(count, len(FIXED))):
            if number < len(FIXED):
                cfg = FIXED[number][1](machine, seed + number * 101)
            else:
                cfg = random_case(machine, rng)
            try:
                verify(machine, cfg, claim=claim)
            except CaseFailure as err:
                return f"case {number} ({cfg['label']}): {err}"
        return None

    difference = compare(args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(FIXED))} calls of FUN_{FUNC:08x} sfile_record_linker")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = compare(args.seed, args.count, claim=claim)
            if not caught:
                raise SystemExit(f"FAIL mutation {claim} not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()