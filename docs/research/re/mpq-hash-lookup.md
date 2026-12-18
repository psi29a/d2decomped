# MPQ hash lookup `FUN_004155d0`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the
disassembly of `0x4155d0..0x41569c` with Ghidra headless (Disasm, 2026-12-18).
storm-file.md documents the archive search `FUN_00417f10` ending in "the
archive's hash lookup (`FUN_004155d0`)"; names.tsv's storm_verify_signature row
uses its result as the signature entry. `XrefsTo 0x4155d0` measured on the same
date found the callers FUN_004172f0 (two sites) and FUN_00417f10 (one). The name
hash helper `FUN_00415330` is unnamed; its tail was re-measured then too: it
takes the string from EAX, a seed word on the stack, cleans one word (ret 4) and
runs a per-character mix over a table at `0x779048`. The name below is the one
the tracing agent chose.

```sh
cd tools/emu
.venv/bin/python mpq_hash_lookup.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004155d0` | `mpq_hash_lookup` | EAX a name string, ECX an archive object (+0x138 → a header whose +0x18 is the slot count; +0x140 the 16-byte-entry table); stack (id word, type byte; `ret 0x8`). Hashes the name three times with seeds 0/1/2, starts at (N-1) & hash0 — an empty start answers -1 at once — then walks the ring by (idx+1) & (N-1), stopping on wrap or an empty slot; entries whose dwords +0/+4 equal hash1/hash2 are eligible unless state -2; an exact id/byte pair returns its index, a zero-wildcard one records it as the best candidate. Callers above | not compared: d2d looks members up inside its MPQ reader |

## The disassembly

```text
004155d0 PUSH EBP frame; SUB 0x10; PUSH EBX/ESI/EDI       ; no canary here
004155d9 PUSH 0 / CALL 0x415330 (name in EAX)             ; hash seed 0 -> EBX the mask
004155e6 PUSH 1 / CALL 0x415330                           ; hash seed 1 -> [EBP-8]
004155f2 PUSH 2 / CALL 0x415330                           ; hash seed 2 -> [EBP-0xc]
004155fe EAX=[EDI+0x138]; ECX=[[EAX]+0x18]; EDI=[EDI+0x140]   ; count and entry base
0041560d LEA EAX,[ECX-1]; AND with EBX                    ; start = (N-1) & hash0, into ECX
00415612 EDX=start<<4 + base; OR ESI,-1                   ; -1 becomes the fallback answer
0041561e CMP [EDX+0xc],-1 / JZ done                       ; empty start answers -1
00415630 body: CMP [EDX],[EBP-8] and [EDX+4],[EBP-0xc]    ; both pair dwords must equal hashes 1/2
0041563f CMP [EDX+0xc],-2 / JZ advance                    ; state -2 skips the entry
00415645 SI=[EDX+8] vs stack word, BL=[EDX+0xa] vs stack byte
00415655 JZ found -> return ECX at once                   ; exact id and byte
00415657 wildcard: zero id or matching id, zero byte or matching byte -> [EBP-4]=ECX
00415671 advance: ECX=(ECX+1) & (N-1); == start -> done; next slot empty (-1) -> done
00415688 MOV EAX,[EBP-4] / RET 0x8                        ; best candidate, or -1
```

## What it does

This is the archive member lookup storm-file.md routes file searches through:
given a name it hashes it three ways and uses two of the answers to recognize an
entry's stored hash pair while the first picks where in the ring to start. The
search walks slots by index; a free slot (state -1) ends it, while reserved
slots (state -2) and hash-mismatched entries are skipped; within an eligible
entry an exact id-and-type match ends the search immediately with that slot,
while a slot whose zero bytes stand in for either argument is kept as the best
partial candidate. The answer leaves as the exact slot when one
was hit, otherwise the last partial candidate, and -1 when nothing matched or the
start was free.

## Oracle

`tools/emu/mpq_hash_lookup.py` replaces the hash helper with scripted answers —
the first doubles as the start mask — and checks the walk through its answer:
fixed cases cover an exact match at the computed start, an empty start that
short-circuits to -1 despite a live candidate one slot on, a zero-id wildcard,
a zero-byte wildcard, state -2 entries skipped for -1, and a whole-ring walk
whose answer is the last candidate; random cases re-roll the count, the start
and the entry fields. Planted defects — `start_slot_misread`,
`empty_check_wrong`, `pair_check_and_or`, `state_minus2_kept`,
`exact_records_instead_of_returning`, `id_zero_rejected`, `byte_zero_rejected`,
`advance_without_start_check` and `answer_is_start` — each diverge on a fixed
case (the self-check proves it) and are caught at the default count and at
`--count 1`.

The ring order came from re-reading the loop after a first draft mis-modelled
it: the candidate record does not stop the walk; only an exact match does, and the
stop-on-wrap check runs before the next slot's body rather than after.