# FUN_00417b80 — `sfile_list_linker`

Traced 2026-12-18 with tools/emu/sfile_list_linker.py. 161 bytes, `0x417b80`,
ending at the last `RET 0xc` of three exits at `0x417c1e`. storm-file.md:23 and
:70 already cite it as the file list's linker — "`FUN_00417b80` with mode 1
inserts after the head (newest first)" — over the TSList conventions at
storm-file.md:65-71, and sfile_handle_teardown.py decodes the same encoded
BEFORE words. The one caller is the record constructor `sfile_record_new`
(names.tsv): with its first stack word nonzero it pushes (the new record or 0,
its own first word, 0) and runs this linker with ECX = 0x70836c, the file list
object; both SFileOpenFileEx call sites (FUN_004192f0 at 0x4193db and 0x41953f,
storm-file.md's table) pass mode word 1. The empty-list shape the image ships
with was read from the bytes at 0x70836c (the object's +0 word is 0 and the head
word at 0x708370 points at itself) plus the static constructor at 0x6ca810,
which stores ~head into the head's BEFORE slot.

## Disassembly (0x417b80..0x417c29)

| Address | Instruction | Meaning |
| --- | --- | --- |
| 00417b80..8a | `PUSH EBP/EBX/ESI/EDI` / `MOV EBP,ESP` / `MOV EBX,[EBP+8]` / `TEST` | three stack words (record, mode word, anchor), ECX holds the list object; EBX is the record word and 0 leaves it for the head slot |
| 00417b8b..96 | `MOV EAX,EBX` / `JNZ` / `LEA EAX,[ECX+4]` / `MOV EDI,[EAX]` / `TEST` / `JZ 00417bc1` | N is the record or, on a NULL record, the head slot ECX+4; the unlink block runs only when [N].NEXT is non-zero |
| 00417b98..a9 | `MOV ESI,[EAX+4]` / `TEST` / `JGE` / `NOT ESI` or `SUB/ADD` / `MOV [ESI],EDI` | the BEFORE word decodes two ways — signed negative through `NOT`, otherwise pred + node − [succ].BEFORE — and the decoded slot takes N's successor (the encoding storm-file.md:65-71 documents) |
| 00417bac..bd | `MOV EDX,[EAX]` / `MOV ESI,[EAX+4]` / `MOV [EDX+4],ESI` / `MOV [EAX],0` / `MOV [EAX+4],0` | after that store the code re-reads N's two words and hands them back raw: the successor's +4 takes the encoded BEFORE word as written, then N's words are cleared |
| 00417bc1..d1 | `MOV EDX,[EBP+0x10]` / `TEST` / `JNZ` / `LEA EDX,[ECX+4]` / `MOV ESI,[EBP+0xc]` / `SUB ESI,1` / `JZ 00417be9` | D is the anchor word or the head slot; a mode word of 1 takes the mode-1 splice at 0x417be9 |
| 00417bd3..e6 | `MOV ECX,[EDX]` / `MOV [EAX],ECX` / `MOV ESI,[ECX+4]` / `MOV [EAX+4],ESI` / `MOV [ECX+4],EBX` / `POP...` / `MOV [EDX],EAX` / `RET 0xc` | the generic splice for any other mode word: S = [D]; N.NEXT := S and N.BEFORE := [S].BEFORE put N between D and S; [S].BEFORE takes the raw record word — zero when the record was NULL — and [D] takes N |
| 00417be9..f3 | `MOV [EAX],EDX` / `MOV ESI,[EDX+4]` / `MOV [EAX+4],ESI` / `MOV ESI,[ECX]` / `MOV ECX,[EDX+4]` | the mode-1 splice: N.NEXT := D and N.BEFORE := T = [D].BEFORE; U is read from the object's +0 word before ECX turns to scratch holding T |
| 00417bf6..80b | `TEST` / `JGE 00417c08` / `NOT ECX` / `MOV [ECX],EAX` / `MOV [EDX+4],EBX` | T negative ignores U: the node word goes to ~T, then [D].BEFORE takes the raw record word — this exit answers with EAX still at N |
| 00417c08..1e | `TEST ESI,ESI` / `JGE 00417c13` / `MOV EDI,[EDX]` / `SUB/ADD` or `ADD ECX,ESI` / `MOV [ECX],EAX` / `MOV [EDX+4],EBX` | T non-negative: U negative reads F = [D] and writes to T + D − F.BEFORE; U not negative writes to T + U. The raw record word lands in [D].BEFORE, so the NULL-record call stores 0 there rather than the head pointer; T = 0 (the unlink block having just cleared it) sends that write through address 0 |

## Reading

The list is circular: the head's NEXT word reaches the first record and its
BEFORE word tracks the newest one, which is what storm-file.md:70's "newest
first" inserts against — mode 1 appends after the node the head's BEFORE word
names and re-points that word at the new record (the probe of two consecutive
mode-1 calls on an empty list reproduces exactly the shape storm-file.md's
offset table describes). The encoded BEFORE words carry pred + node −
succ.BEFORE, with a complement standing for the head as predecessor; sfile_handle_teardown.py decodes the same pair.

Two details matter for a port: the raw-record-word stores in [D].BEFORE mean a
NULL record writes 0 where a live record writes its own pointer, and the mode-1
splice with T = 0 writes through address 0 — reachable only when the unlink
block has just cleared the head's words on a NULL-record call, which in turn
needs SMemAlloc to fail inside sfile_record_new. Whichever exit runs, EAX leaves
holding N (the node word or the head slot); the function calls nothing.

## Oracle

`tools/emu/sfile_list_linker.py` runs game.exe with no hooks: the model replays
the unlink block and both splices over the dwords the call sees, and compares
the list object's and the arena's words — page 0 included, since the NULL-record
path reads and writes through it — plus EAX and ESP (the constant `RET 0xc`
answer). Fixed cases cover the empty-head complement path, the append with a
roomy head word, an insert before a mid-list node, the generic splice, an
arithmetic-path unlink followed by the mode-1 splice, the NULL-record call that
unlinks the head itself and writes through zero, the negative-U bias path, a
complement-path unlink combined with a generic splice, the NULL-record generic
self-splice and a positive U; random cases re-roll the inputs, with a strict
replay rejecting any draw whose reads or computed write targets leave the
tracked words. Planted defects — `null_uses_object_base`,
`null_head_unlink_skipped`, `decode_paths_swapped`,
`negative_before_not_decoded`, `target_drops_succ_field`,
`succ_takes_decoded_before`, `mode_check_off_by_one`, `generic_ignores_a3`,
`offset_bias_skipped` and `final_store_writes_n` — diverge on a fixed case, so
each is caught at the default count and at `--count 1` (run 2026-12-18:
`cd tools/emu && .venv/bin/python sfile_list_linker.py --exe /path/to/game.exe --mutation-check`).