# The character save upload sends the .d2s in 0xff-byte packets `FUN_004781d0`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the disassembly of
`0x4781d0..0x478342`, 2026-12-18. loading-screen.md's "The bar (game types 6..9)" section records
this as the bar upload and character-save-read.md ties its input to `character_save_read`
(`FUN_00478040`); this page re-reads the body byte by byte and ties the routine to its oracle.

```text
004781dc  MOV EDI,ECX / LEA EBX,[EBP-0x4] / [EBP-8] = EDI / [EBP-4] = 0
004781eb  CALL FUN_00478040                         ; character_save_read, the length out via EBX
004781f2  TEST ESI,ESI / JZ                         ; a null answer takes the fatal:
004781f9  PUSH 0x232 / CALL FUN_00408090 / PUSH EAX / PUSH 0x6cc837 / CALL FUN_00408a60 / exit(-1)
00478218  TEST EDI,EDI / JZ                         ; prog flag (ECX) gates the bar:
00478220  XOR EDX,EDX / XOR ECX,ECX / CALL FUN_00478160    ; bar_wait_frames(0, 0)
00478225  EBX = [EBP-4] (length) / EAX = length / CDQ / IDIV 0xff   ; total, signed
00478232  [EBP-4] = 0 / EDI = total / TEST EDI / JLE tail
loop:                                              ; per 0xff-byte chunk, total times
00478240  [EBP-0x114] = 0x6c / [EBP-0x112] = length / [EBP-0x113] = 0xff
00478260  copy 0xff bytes from the buffer into the header + 6
00478284  PUSH header / PUSH 0 / PUSH 0x106 / CALL FUN_0052ae50     ; the queue sender, RET 0xc
00478289  DAT_0x7a6af8 += 0x106 / DAT_0x7a6b00 += 1
0047829a  prog: CALL FUN_00478160 with (chunk index, total)
004782b2  index++; loop while index < total
tail:
004782b7  rem = length - total * 255
004782c7  [EBP-0x114] = 0x6c / [EBP-0x112] = length / [EBP-0x113] = rem (byte)
004782da  rem > 0: copy rem bytes into the header + 6
004782f3  ESI = rem + 7 / PUSH header / PUSH 0 / PUSH ESI / CALL FUN_0052ae50
00478308  DAT_0x7a6af8 += rem + 7 / DAT_0x7a6b00 += 1
00478321  PUSH 0 / PUSH 0x262 / EDX = 0x6d722c / CALL FUN_0040b3c0  ; operator delete(buf)
00478326  total == 0: DAT_0x7bb3b4 = 0, RET
00478337  EAX = (total << 8) / total = 256 / DAT_0x7bb3b4 = EAX / RET
```

Fastcall with ECX the progress flag and a plain RET. The packet is six header bytes — marker 0x6c,
the chunk size byte (0xff in the loop, `rem` in the tail), the whole length as a little-endian dword —
followed by the payload, and the queue sender's first argument is the payload plus 7 (0x106 for a 0xff-byte
chunk). loading-screen.md reads the header as "0x6c, len, offset, up to 0xff bytes"; the
middle dword is the whole file length at each site, so the receiver tracks the offset itself. The
bar closes at 256 when at least one complete 0xff-byte chunk was sent, but a short tail-only save
sends a tail packet while the progress total stays 0 and the bar ends at 0; the division at
0x478337 computes `(total * 256) / total`, which is 256 for any nonzero total.

```sh
cd tools/emu
.venv/bin/python character_save_upload.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004781d0` | `character_save_upload` | Fastcall (ECX the progress flag), plain RET. Reads the save through `character_save_read` (FUN_00478040; a null answer raises the internal error at line 0x232), then queues it in 0xff-byte packets: a six-byte header (0x6c, the chunk-size byte, the length dword) plus the payload through the queue sender FUN_0052ae50 with size payload+7, the byte counter DAT_0x7a6af8 and the packet counter DAT_0x7a6b00 gaining with each, `bar_wait_frames` (FUN_00478160) between packets while the flag is set (first with (0,0), then with the chunk index and the total), the buffer freed through FUN_0040b3c0 with ".\GAME\Msg.cpp" line 0x262, and DAT_0x7bb3b4 set to 256 when at least one complete chunk went, or 0 for the empty buffer and for a short tail-only save. XrefsTo: one call site, `FUN_0044e200` (`game_boot_init`) at 0x44e2aa with ECX 1 for game types 6..9 (measured 2026-12-18) | no counterpart found in the tree (measured 2026-12-18) |

## What belongs to it

The caller gate is game-boot-init.md's: `game_boot_init` calls this for game types 6..9
(DAT_0x7a0610 in {6,7,8,9}), measured at 0x44e28c..0x44e2aa, 2026-12-18, with ECX 1 at each of those types. The
input function `character_save_read` is documented in character-save-read.md with its own oracle:
the .d2s path from the save folder and the character name, `fopen`/`ftell` for the length through
the EBX out word, and the debug-allocated buffer the upload then frees.

loading-screen.md's bar section describes the packet loop and `bar_wait_frames` (FUN_00478160,
game-frontier.md): eight redraws of the loading screen with the bar at
`(((ECX*8) << 8) + i*0x100) / (EDX*8)`. The counters DAT_0x7a6af8 / DAT_0x7a6b00 are the queue
sender's byte and packet counters net-join.md follows for the logon packet; the queue sender
FUN_0052ae50 takes (size, 0, buffer) with RET 0xc (logon_tcpip_packet.py). The final store to
DAT_0x7bb3b4 is the bar width `load_bar_width` (FUN_00478150) reads, set here to 256 or 0
rather than through the bar setter FUN_00478130.

## Oracle

`tools/emu/character_save_upload.py` maps the PE image, hooks the save read (answering a pre-seeded
buffer or 0), `bar_wait_frames`, the queue sender (logging each packet's six header bytes), the
operator delete and the fatal reporter, seeds the two counters and the bar, and calls the real
function. The model predicts the ordered hook log, the counter deltas, the bar, the result
(ret + EAX, or the halt's file and address) and ESP. 17 fixed cases cover the chunked upload with
and without the bar, exact multiples, the empty buffer, the null read's fatal and the negative-length
signed edges; 25 planted model defects are each caught by a fixed case at the default count and at
`--count 1` (run 2026-12-18).