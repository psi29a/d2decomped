# FUN_00478040 — `character_save_read`

The loader behind the loading screen's packet loop: loading-screen.md "The bar (game
types 6..9)" records that `FUN_0044e200` calls `FUN_004781d0` for game types 6..9 and
that function sends the buffer `FUN_00478040` returns, with a fatal at line 0x232 when
the answer is null. XrefsTo on 0x478040 turns up the single unconditional call at
0x4781eb inside `FUN_004781d0` (measured 2026-12-13).

## The disassembly (0x478040..0x478121)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x478043 | `SUB ESP,0x5f4` | two 0x400-byte locals: the folder at `[EBP-0x5f4]`, the path at `[EBP-0x1f4]` |
| 0x478049..0x47806c | `CMP byte ptr [0x7a05c4],0` / `JZ` past / `PUSH 0x1eb` / `CALL FUN_00408090` / `PUSH EAX` / `PUSH 0x6cc837` / `CALL FUN_00408a60` / `ADD ESP,0xc` / `PUSH -1` / `CALL FUN_00681e09` | the character name's first byte must be set, else the abort trio at line 0x1eb (runtime-support.md "The internal-error path") |
| 0x478071..0x47807d | `MOV EDX,0x400` / `LEA ECX,[EBP-0x5f4]` / `CALL FUN_00407050` | the save folder into the first local, its size in EDX |
| 0x478082..0x47809a | `PUSH 0x7a05c4` / `PUSH EAX` / `PUSH 0x6d4230` / `PUSH ECX` / `CALL FUN_006823fd` | the CRT's sprintf: the second local, `"%s%s.d2s"`, the folder, the name |
| 0x47809f..0x4780ab | `LEA EDX,[EBP-0x1f4]` / `PUSH 0x6cdc90` / `PUSH EDX` / `CALL FUN_0068239a` | `fopen(path, "rb")`; the caller cleans both call's words with `ADD ESP,0x18` at 0x4780b2 |
| 0x4780b5..0x4780d9 | `TEST ESI,ESI` / `JZ 0x4780d3` | a null handle returns 0 |
| 0x4780b9..0x4780c8 | `PUSH 0x2` / `PUSH 0` / `PUSH ESI` / `CALL FUN_00684a2a` / `ADD ESP,0xc` / `TEST EAX,EAX` / `JZ` | `fseek(stream, 0, SEEK_END)`; a non-zero answer gives up |
| 0x4780ca..0x4780d0 | `PUSH ESI` / `CALL FUN_00681fdc` | `fclose(stream)`, then 0 |
| 0x4780dc..0x4780e6 | `CALL FUN_00684935` / `MOV [EBX],EAX` | `ftell(stream)` gives the file length, stored through the out word EBX points at |
| 0x4780e1..0x4780ed | `PUSH 0` / `PUSH 0` / `PUSH ESI` / `CALL FUN_00684a2a` / `ADD ESP,0x10` | the rewind to offset 0, whence 0 |
| 0x4780f2..0x4780fe | `MOV ECX,[EBX]` / `PUSH 0` / `PUSH 0x1ff` / `MOV EDX,0x6d722c` / `CALL FUN_0040b380` | the debug allocator: that many bytes, `".\GAME\Msg.cpp"`, line 0x1ff (celcmp.md, exceptions.md) |
| 0x478103..0x47810c | `PUSH ESI` / `PUSH 1` / `PUSH EAX` / `PUSH EDI` / `CALL FUN_00684782` | `crt_fread(buffer, length, 1, stream)` |
| 0x478111..0x478121 | `PUSH ESI` / `CALL FUN_00681fdc` / `ADD ESP,0x14` / `MOV EAX,EDI` / `POP` / `RET` | `fclose(stream)`, then the buffer in EAX |

Two hundred and twenty-six bytes, no stack argument, and one custom-convention input:
EBX. The caller `FUN_004781d0` sets `LEA EBX,[EBP-4]` and zeroes that word before the
call, then reads it back at 0x478225, so the length leaves through memory. The read is
`fread(buffer, length, 1, stream)`, one item of the file's length, and the buffer is
the debug allocator's, not a local, so it outlives the call.

```sh
cd tools/emu
.venv/bin/python character_save_read.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00478040` | `character_save_read` | No stack argument, EBX the out word: the name's first byte at `DAT_0x7a05c4` must be set (fatal 0x1eb), `FUN_00407050` fills a 0x400 local with the save folder, the CRT formats `"%s%s.d2s"` from the folder and the name, `fopen` takes it `"rb"`, a measure seek to the end gives the length (written through EBX), the handle is rewound, the debug allocator takes that many bytes at `.\GAME\Msg.cpp` line 0x1ff, one `crt_fread` fills it and `fclose` runs. Returns the buffer, or 0 when the file is missing or the measure seek failed. Caller `FUN_004781d0` (loading-screen.md) | no counterpart found in the tree |

## What belongs to it

The name at `DAT_0x7a05c4` is the character's (automap.md:295, and
unnamed-frontier.md:81 builds `<save dir><account>\<user>.key` from `0x7a0500` and
`0x7a05c4`), and `FUN_00407050` is the save folder the same docs describe for
`*.d2s` searches. player-frontier.md:71 traces `d2s_file_load` (`FUN_005343a0`), which
reads `%s%s.d2s` through the CRT's stream calls as well; this function is the reading
half the loading screen uses, and its caller ships the buffer in packets
`0x6c, len, offset, up to 0xff bytes` through `FUN_0052ae50`.

The allocator's line number 0x1ff and the abort's 0x1eb both belong to `.\GAME\Msg.cpp`,
the string at `0x6d722c`, which is the gaps row's file for this address.

## Oracle

`tools/emu/character_save_read.py` hooks the folder call, the CRT's sprintf, `fopen`,
`fseek`, `ftell`, `fclose`, the debug allocator and `crt_fread`, and writes the folder
and the name into their own buffers so the path the function builds is observed rather
than assumed. Pointers the model cannot predict come back tagged (`stream`, `buffer`).
Each case passes its out word in EBX and compares EAX, the nine call steps, the out
word and the bytes the read left in the buffer. The abort calls are hooked and
`FUN_00681e09` raises, because game.exe exits there. Eight fixed shapes cover the
ordinary read, the closed name gate, a missing file, a failed measure seek, an empty
file, the length at the allocator's line bound, an empty folder and a longer name, and
the random sweep varies the strings, the length, the payload and both answers.
