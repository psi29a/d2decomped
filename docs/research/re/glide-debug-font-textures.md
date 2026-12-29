# FUN_0050b860 — `glide_debug_font_textures`

The debug font's texture upload. XrefsTo on 2026-12-29 lists one call site,
`FUN_00509670` at `0050979d` (/tmp/bk865-x.txt): the Glide open's
texture-memory shares pass TMU 0's low address out of `DAT_0087eaa4` and the
card's alignment out of `DAT_0087efbc`, then add this function's answer to the
running parent address before the floor cache. video-drivers.md:362 describes
that caller and calls this "FUN_0050b860's area". d2d draws through its own
renderer, so replaced.tsv:211 records the function as unported.

## The disassembly (0x50b860..0x50b9d2)

Entry: ECX a low texture address, EDX the card's texture alignment; plain RET.

| Address   | Instruction                                       | Reading                                                                        |
|-----------|---------------------------------------------------|--------------------------------------------------------------------------------|
| 0x50b868  | `LEA EAX,[EDX - 1]; TEST AL,AL`                   | the alignment minus one, tested through its low byte                           |
| 0x50b86d  | `MOV ESI,0x80; MOV [EBP-4],ESI`                   | the slot starts at 0x80 bytes                                                  |
| 0x50b876  | `JNS 0x50b884`                                    | bit 7 of `alignment - 1` clear keeps the slot at 0x80                          |
| 0x50b87a  | `OR EDX,ESI; ADD EDX,1`                           | with bit 7 set the slot becomes `(alignment - 1 \| 0x80) + 1`                  |
| 0x50b884  | `LEA EDX,[ESI + ESI*2]; SHL EDX,5`                | the byte count: the slot times 96, kept at `[EBP-0x14]` and answered at the end |
| 0x50b88a  | `TEST ECX,EAX`                                    | does `alignment - 1` share a bit with the low address                          |
| 0x50b88f  | `JZ 0x50b898`                                     | sharing no bit, glyph 0's slot starts at the low address itself                |
| 0x50b891  | `OR EAX,ECX; ADD EAX,1`                           | otherwise `(alignment - 1 \| low) + 1`                                         |
| 0x50b8a9  | `CALL 0x40b380`                                   | a 0x80-byte scratch block, `.\\Src\\glDebugFont.cpp` line 0x62                 |
| 0x50b8b1  | `MOV [0x72f2c4],EAX`                              | the scratch block is left in that word                                         |
| 0x50b8bd  | `MOV EBX,0x8800d8`                                | the table of 96 texture addresses                                              |
| 0x50b8ca  | `MOV EDX,[0x88044c]`                              | the font bitmap FUN_0050b9e0 built                                             |
| 0x50b8d0  | `MOV dword ptr [EBX],ECX`                         | glyph i's address goes into the table                                          |
| 0x50b8d5  | `LEA ESI,[ECX + EDX*1]`                           | the glyph's 0x80 bytes out of the bitmap                                       |
| 0x50b8da  | `MOV EAX,[0x880450]`                              | the texture the glyphs are bound to                                            |
| 0x50b8e9  | `MOVSD.REP ES:EDI,ESI`                            | the copy into the scratch block, 0x20 dwords                                   |
| 0x50b8f1  | `CALL dword ptr [0x87eab8]`                       | the Glide call: the texture, that address, 3 and `0x72f2b4`                    |
| 0x50b8fa  | `ADD dword ptr [EBP-8],ECX`                       | the next glyph's slot is one slot further on                                   |
| 0x50b907  | `CMP EBX,0x880258; JL 0x50b8c4`                   | 96 glyphs, the table ending where the drawing state starts                     |
| 0x50b91b  | `CALL 0x40b3c0`                                   | the scratch block freed, the same file, line 0x70                              |
| 0x50b928  | `OR EAX,0xffffffff`                               | the -1 words in the drawing state                                              |

The tail at `0x50b920..0x50b9c9` initialises the debug-text drawing state at
`0x880258..0x8802c0`: twenty floats and four -1 words. The x87 stack starts
empty, so `FLDZ`/`FLD1` supply 0.0 and 1.0, `FLD [0x6dd510]` and
`FLD [0x6dd50c]` supply 256.0 and 128.0, and the stores drain it back to empty.

## The oracle

`tools/emu/glide_debug_font_textures.py` plants a low address, an alignment, a
font bitmap and a texture id, runs the function with the allocator, the free
and the Glide slot hooked, and compares the answer, `DAT_0072f2c4`, the 96
table entries, the scratch block's last glyph, the ordered callee log and the
whole `0x880258..0x8802c0` block with a Python model. The hooks keep the
allocator's block, the free's arguments and the Glide call's four arguments out
of the claim's reach, so the model owns the slot arithmetic, the loop, the x87
sequence and the return value. Seven fixed cases cover an alignment whose bit 7
is clear, the two alignments that set it, a low address that shares bits with
the alignment and one that shares none, a zero low address and a low address
whose top byte is set; random pairs bring the total to 24 at the default count.
Twelve planted defects — the slot floor dropped, the slot's plus one dropped,
the start's alignment or plus one dropped, the start's shared-bit test dropped,
the glyph or table stride dropped, the texture id ignored, the mip level
changed, the free's line changed, the out word dropped and the answer returning
the slot instead of the byte count — each diverges; caught at the default count
and at `--count 1`.