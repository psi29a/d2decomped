# FUN_00419700 — `audio_stream_record_ctor`

storm-file.md line 243 currently lists the list first; the disassembly shows
`(mode, extra, flags; ret 0xc)` with ECX the list: allocates 0x50 + extra bytes
tagged `.?AUAUDIOSTREAM@@` (flags | 8), zeroes the link, and links it into the
list when one is given (`FUN_00417d80`). Caller `FUN_0041b280`
(`sfile_open_wave_stream`, whose own description in sfile-open-wave-stream.md:52
says the audio-stream record "comes from `FUN_00419700`"). The three sibling
constructors at storm-file.md:284 (archive, event and request) have the same
shape with different constants.

## The disassembly (0x419700..0x419751)

| Address   | Instruction                                | Reading                                              |
|-----------|--------------------------------------------|------------------------------------------------------|
| 0x419703  | `MOV EAX,[EBP+0x10]` / `OR EAX,8`          | smem flags = the third stack word, bit 8 forced      |
| 0x41970c  | `MOV EDI,ECX`                              | the incoming ECX (the list) is saved                 |
| 0x41970e  | `MOV ECX,[EBP+0xc]` / `ADD ECX,0x50`       | size = the second stack word + 0x50                  |
| 0x419711  | `PUSH -2` / `PUSH 0x708408`                | line -2; the string that reads ".?AUAUDIOSTREAM@@"   |
| 0x41971c  | `CALL 0x00413020`                          | storm_mem_alloc(size, tag, line, flags\|8)           |
| 0x419725  | `MOV dword [EAX],0` / `[EAX+4],0`          | the fresh record's link pair is zeroed               |
| 0x419736  | `XOR ESI,ESI`                              | a failed allocation leaves the answer null           |
| 0x419738  | `MOV EAX,[EBP+0x8]` / `TEST` / `JZ`        | the first stack word gates the insert call          |
| 0x41973f  | `PUSH 0` / `PUSH EAX` / `PUSH ESI`         | list insert: link = record (0 after failure), mode  |
| 0x419745  | `MOV ECX,EDI` / `CALL 0x00417d80`          | the saved list is thiscall; where = 0                |
| 0x41974b  | `POP EDI/ESI/EBP` / `RET 0xc`              | answer = record or 0; three stack words pop         |

Two details beyond the storm-file line: the insert runs even when the allocation
failed (the link word is then 0), and the first stack word (the insert mode) serves as the insert's
mode argument — `FUN_00417d80`'s family takes "ECX = list, stack link, mode,
where" (storm-file.md:238), where mode 1 links after `where` and any other value
before it. The only call site, `sfile_open_wave_stream` at 0x41b57b, passes ECX
0x708384 (the audio-stream list) with mode 2, extra 0 and flags 0; the string at
0x708408 reads `.?AUAUDIOSTREAM@@` in the loaded image.

## The oracle

`tools/emu/audio_stream_record_ctor.py` hooks `FUN_00413020` (logging its four
stack words and answering a scripted fake record or null) and `FUN_00417d80`
(logging ECX and its three stack words). It checks the callee call lists against
the model, the returned answer, the zeroed link pair with the record's +8 left
as junk, the post-call ESP after `ret 0xc`, and the EBX/ESI/EDI sentinels. Fixed
cases cover allocation success × mode 0/1/2 plus a wrapping size and real-caller
values; random padding runs to `--count` (default 60). Six planted defects —
missing flag bit 8, size without the extra bytes, a link call when the mode word
is zero, no link after a failed allocation, a where word that is not zero and the
list taken from the extra — each diverge on a fixed case.