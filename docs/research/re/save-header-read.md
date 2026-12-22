# Save header read `FUN_0043c8a0`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the
disassembly of `0x43c8a0..0x43caa0` with Ghidra headless (Disasm, 2026-12-21).
`XrefsTo 0x43c8a0` the same day found a single call site, `FUN_00438f70` at
`0x439043` — the save-folder scan char-select.md documents ("`FUN_0043c8a0` reads
its header", and its section "The header read" already describes what this oracle
pins: the `%s%s.d2s` open, the 0x2000-byte read, the magic and version gates with
the old and new field layouts, and the 0x22-byte stat string). The CRT side is
named elsewhere: `save_path_resolve` (`FUN_00407050`, save-path-resolve.md),
`_sprintf`/`_fopen`/`_fclose` through their wrappers at `0x6823fd`/`0x68239a`/
`0x681fdc`, and `crt_fread` (`FUN_00684782`). The two-byte encoder is
`FUN_006bbf40` (char-select.md: "the bytes ... read back by `FUN_006bbf20`"); it
runs natively in this oracle.

```sh
cd tools/emu
.venv/bin/python save_header_read.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0043c8a0` | `save_header_read` | Fastcall ECX a file name, EDX a 0x22-byte stat string out: an empty first byte reports line 0xe9 and exits −1; the save folder from `save_path_resolve`, `%s%s.d2s` through `_sprintf`, `_fopen` "rb", up to 0x2000 bytes through `crt_fread`; at least 8 bytes and the magic 0xaa55aa55 required; version ≤ 0x5b takes the old layout (also ≥ 0x47 and a read of ≥ 0x82: status +0x18, class +0x22, level +0x24, appearance +0x26, colours +0x36), above it the new one needs ≥ 0x14f bytes and version ≤ 0x60 (status +0x24, class +0x28, level +0x2b, appearance +0x88, colours +0x98); writes the stat string — pair for 0xe, eleven appearance bytes (the table at 0x70ccc8 when the first is 0), class + 1 with a byte wrap, eleven colour bytes, the level byte, the encoded status word, the pair for 0, then ff ff ff 0; returns 1, or 0 through `_fclose` on any gate failure | char-select.md documents it for the folder scan; this oracle pins the behaviour itself |

## The disassembly

```text
0043c8a0 PUSH EBP / MOV EBP,ESP / MOV EAX,2604 / CALL 6831b0 (stack probe) /
         PUSH EBX,ESI,EDI / MOV EBX,ECX / XOR EDI,EDI / MOV ESI,EDX
0043c8b4 CMP byte[EBX],0 / JZ error: PUSH 0xe9 / CALL 408090 / PUSH EAX /
         PUSH 6cc837 / CALL 408a60 / ADD ESP,0xc / PUSH -1 / CALL 681e09
0043c8da MOV EDX,400 / LEA ECX,[EBP-604] / CALL 407050        ; save_path_resolve
0043c8ea PUSH EBX(name) / LEA EAX,[EBP-604] / PUSH EAX /
         LEA ECX,[EBP-2004] / PUSH 6d4230 ("%s%s.d2s") / PUSH ECX / CALL 6823fd
0043c903 LEA EDX,[EBP-2004] / PUSH 6cdc90 ("rb") / PUSH EDX / CALL 68239a (fopen)
0043c914 EBX=handle / ADD ESP,18 / TEST EBX,EBX / JNZ ok; return 0 (no fclose)
0043c927 ok: PUSH handle / PUSH 2000 / LEA EAX,[EBP-2604] / PUSH 1 / PUSH EAX /
         CALL 684782 (crt_fread) / ADD ESP,10
0043c93e CMP EAX,8 / JC fail; CMP [EBP-2604],aa55aa55 / JNZ fail   ; the read gate
0043c957 ECX=[EBP-2600] (version at +4); CMP ECX,5b / JA new
         old: CMP EAX,82 / JC fail; CMP ECX,47 / JC fail
         BL=byte[+22] class / DL=byte[+24] level / EAX=word[+18] status /
         src=lea +26 (appearance) / dst2=lea +36 (colours)
         new: CMP EAX,14f / JC fail; CMP ECX,60 / JA fail
         BL=byte[+28] class / DL=byte[+2b] level / EAX=word[+24] status /
         src=lea +88 / dst2=lea +98
0043c9ca PUSH 0xe / PUSH ESI(out) ; save the word, DL and the pointers frame-side /
         CALL 6bbf40                                        ; pair for 0xe at out+0
0043c9db EAX=src record / ESI+=2 / CMP byte[EAX],0
         zero: copy bytes [70ccc8+i] for i=0..0xa           ; the default appearance
         non-zero: copy the 11 source bytes (dword, dword, word, byte) to out+2
0043ca20 copy the 11 colour bytes from dst2 to out+0xe; BL+=1 stored at out+0xd
         (a byte wrap); out+0x19 = DL (level); out+0x1a..+0x1b = 6bbf40 of the
         status word; out+0x1c..+0x1d = 6bbf40 of 0; out+0x1e..+0x20 = ff;
         out+0x21 = 0
0043ca7f fail: PUSH handle / CALL 681fdc (fclose) / return EDI (0; success sets 1)
```

## What it does

The first argument is a character-save file name and the second a 0x22-byte
output buffer. An empty first byte of the name takes the internal-error path —
`FUN_00408090` with line `0xe9`, `FUN_00408a60` over the empty string at
`0x6cc837`, then `FUN_00681e09` with −1. Otherwise `save_path_resolve` fills a
frame buffer with the save folder, `_sprintf` formats `"%s%s.d2s"` from it and
the name, and `_fopen` opens that in `"rb"`. A null handle returns 0 having
written nothing — no close runs on that path.

The CRT fread wrapper reads up to 0x2000 bytes; fewer than 8, or a first dword
other than `0xaa55aa55`, fail the call. The version word at +4 chooses: at most
`0x5b` is the old layout, which additionally needs a read of at least `0x82` and
a version of at least `0x47`; above `0x5b` the new layout needs at least `0x14f`
bytes read and a version of at most `0x60`. Any gate failure closes the file and
returns 0.

On success the stat string is written through `FUN_006bbf40`'s two-byte form
(value | 0x80, (value >> 7) | 0x80): out+0 gets the pair for `0xe`; out+2 gets
eleven appearance bytes from the layout's old +0x26 or new +0x88 offset — when
their first byte is 0 the eleven bytes come from the table at `0x70ccc8`
instead; out+0xd gets the class byte incremented with a plain byte wrap (old
+0x22, new +0x28); out+0xe gets the eleven colour bytes (old +0x36, new +0x98);
out+0x19 the level byte (old +0x24, new +0x2b); out+0x1a the status word encoded
(old +0x18, new +0x24); out+0x1c the pair for 0; out+0x1e..+0x20 `ff` and
out+0x21 zero. The file closes and 1 returns. char-select.md's folder scan keeps
a file only when this answers 1, then hands the stat string to `FUN_00438ad0`.

## The oracle

`tools/emu/save_header_read.py` runs the real code with the CRT side hooked —
the encoder runs natively — so the event order pins each open, read and close.
Eighteen fixed cases cover the empty-name error path, the null-handle return,
both layouts at their boundary versions and reads, each gate failure (version
too low, version too high, short reads, the wrong magic, fewer than 8 bytes),
the default-appearance table path, the class byte wrapping past `0xff`, distinct
field values for both layouts, and the encoder's high-bit behaviour. Randomised
cases then mix versions around each boundary with random field bytes. Twelve
planted model bugs — an off-by-one on the old layout's upper bound, the old
minimum version moved, the new minimum read moved, the magic check skipped, old
files read at the new offsets, the class byte not wrapped, a shifted level or
appearance or colour offset, the status pair's second byte shifted by 8, the
default marker replaced by zeros and the new layout's upper bound moved — are
each caught at the default count and at `--count 1`.