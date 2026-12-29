# FUN_00417d80 — `sfile_record_linker`

Traced 2026-12-24 with tools/emu/sfile_record_linker.py. 161 bytes,
`0x417d80..0x417e1e`, three stack words popped with `RET 0xc` on each of its
three exits, the list object in ECX. It is the second copy of the intrusive-list
linker storm-file.md:65-71 documents, over the same conventions that
`sfile_list_linker` (`FUN_00417b80`, sfile-list-linker.md) traces: a head link at
ECX+4 whose NEXT word reaches the first record, links of two dwords (NEXT at +0,
the encoded BEFORE word at +4), and a negative BEFORE word standing for the head
as predecessor. XrefsTo measured 2026-12-24 lists one caller,
`audio_stream_record_ctor` (`FUN_00419700`), at `0x419745`: that constructor
allocates the record with `SMemAlloc`, zeroes its two link words and pushes
(the new record or 0, 0, 0), so this copy is reached with mode word 0 and a null
anchor, which is the generic splice.

## Disassembly (0x417d80..0x417e1e)

| Address | Instruction | Meaning |
| --- | --- | --- |
| 00417d80..8d | `PUSH EBP/EBX/ESI/EDI` / `MOV EBP,ESP` / `MOV EBX,[EBP+8]` / `TEST` / `MOV EAX,EBX` / `JNZ` / `LEA EAX,[ECX+4]` | the three stack words are (record, mode word, anchor); N is the record word or, on a NULL record, the head slot ECX+4 |
| 00417d92..96 | `MOV EDI,[EAX]` / `TEST EDI` / `JZ 00417dc1` | the unlink block runs only when [N].NEXT is non-zero |
| 00417d98..aa | `MOV ESI,[EAX+4]` / `TEST` / `JGE` / `NOT ESI` or `SUB/ADD` / `MOV [ESI],EDI` | the BEFORE word decodes two ways — signed negative through `NOT`, otherwise pred + node − [succ].BEFORE — and the decoded slot takes N's successor |
| 00417dac..ba | `MOV EDX,[EAX]` / `MOV ESI,[EAX+4]` / `MOV [EDX+4],ESI` / `MOV [EAX],0` / `MOV [EAX+4],0` | after that store the code re-reads N's two words and hands them back raw: the successor's +4 takes the encoded BEFORE word as written, then N's words are cleared |
| 00417dc1..d1 | `MOV EDX,[EBP+0x10]` / `TEST` / `JNZ` / `LEA EDX,[ECX+4]` / `MOV ESI,[EBP+0xc]` / `SUB ESI,1` / `JZ 00417de9` | D is the anchor word or the head slot; a mode word of 1 takes the mode-1 splice at 0x417de9 |
| 00417dd3..e6 | `MOV ECX,[EDX]` / `MOV [EAX],ECX` / `MOV ESI,[ECX+4]` / `MOV [EAX+4],ESI` / `MOV [ECX+4],EBX` / `POP...` / `MOV [EDX],EAX` / `RET 0xc` | the generic splice for any other mode word: S = [D]; N.NEXT := S and N.BEFORE := [S].BEFORE put N between D and S; [S].BEFORE takes the raw record word — zero when the record was NULL — and [D] takes N |
| 00417de9..f3 | `MOV [EAX],EDX` / `MOV ESI,[EDX+4]` / `MOV [EAX+4],ESI` / `MOV ESI,[ECX]` / `MOV ECX,[EDX+4]` | the mode-1 splice: N.NEXT := D and N.BEFORE := T = [D].BEFORE; ECX then turns to scratch holding T and U is read from [D].BEFORE, the same word |
| 00417df6..805 | `TEST` / `JGE 00417e08` / `NOT ECX` / `MOV [ECX],EAX` / `MOV [EDX+4],EBX` | T negative ignores U: the node word goes to ~T, then [D].BEFORE takes the raw record word |
| 00417e08..1e | `TEST ESI,ESI` / `JGE 00417e13` / `MOV EDI,[EDX]` / `SUB/ADD` or `ADD ECX,ESI` / `MOV [ECX],EAX` / `MOV [EDX+4],EBX` | T non-negative: U negative reads F = [D] and writes to T + D − F.BEFORE; U not negative writes to T + U. The raw record word lands in [D].BEFORE, so a NULL record stores 0 there rather than the head pointer |

## Reading

The list is circular and the head's BEFORE word tracks the newest record, which
is what storm-file.md:70's "newest first" inserts against. The difference from
`sfile_list_linker` is where the mode-1 write target's second term comes from:
`FUN_00417b80` reads the object's +0 word, while this copy leaves ECX holding T
at `0x417df3` and reads U from `[D].BEFORE`, the word it has just stored into
N.BEFORE. With D the head slot on the constructor's path, T and U are the same
word, so the target is T + T; with a negative T the `NOT` arm writes to ~T and
ignores U. The raw-record-word stores in [D].BEFORE mean a NULL record writes 0
where a live record writes its own pointer, and the mode-1 splice with T = 0
writes through address 0 — reachable when the unlink block has just cleared the
head's words on a NULL-record call. Whichever exit runs, EAX leaves holding N
(the node word or the head slot); the function calls nothing.

## The oracle

    cd tools/emu && .venv/bin/python sfile_record_linker.py --exe /path/to/game.exe --mutation-check

No hooks: the model replays the unlink block and both splices over the dwords the
call sees, and compares each dword of the list object and the arena plus EAX and
ESP (the constant `RET 0xc` answer). The low page stays mapped for the run, since
a NULL record reads and writes through address 0. Fixed cases cover: the
empty-head complement path, the append after a record, an insert before a
mid-list node, the generic splice the audio-stream constructor makes, an
arithmetic-path unlink followed by the mode-1 splice, the NULL-record call that
unlinks the head itself, the negative-U bias path, a complement-path unlink
combined with a generic splice, the NULL-record generic self-splice and a
positive U. Random cases re-roll the inputs; a strict replay rejects any draw
whose reads or computed write targets leave the tracked words. Ten planted
defects (`null_uses_object_base`, `null_head_unlink_skipped`,
`decode_paths_swapped`, `negative_before_not_decoded`,
`target_drops_succ_field`, `succ_takes_decoded_before`,
`mode_check_off_by_one`, `generic_ignores_anchor`, `offset_bias_skipped` and
`final_store_writes_n`) diverge on a fixed case, so each is caught at the default
count and at `--count 1`.