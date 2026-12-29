# SOURCE: the chat screen's game-list add — game.exe 1.14d

One function traced here, `build/gaps/functions.tsv` row `00442b90`, cited by
`docs/research/re/chatdlg.md:350` and by `docs/research/re/bugs.md:146` (#140,
the unbounded append). Read from the disassembly of the function and its one
call site; run by `tools/emu/chatdlg_game_list_add.py` (`--mutation-check`).
Re-check with:

```sh
H="${GHIDRA_INSTALL_DIR:+$GHIDRA_INSTALL_DIR/support/analyzeHeadless}"
"$H" tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
  -scriptPath tools/ghidra/scripts -postScript Disasm 0x442b90 0x442c20 /tmp/bk830-d.txt
"$H" tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
  -scriptPath tools/ghidra/scripts -postScript XrefsTo 0x442b90 /tmp/bk830-x.txt
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00442b90` | `chatdlg_game_list_add` | thiscall ECX the MCP 0x05 game-list record at `0x799108`, no stack word, plain `RET`: scans the `DAT_00798ccc` entries of 0x3b bytes from `0x77bdc8` for one whose `+0x33` word equals the record's `+8`. When none does, it writes a new entry at the count and raises the count by 1. No bound on the count | no counterpart: d2d's chat screen keeps no game list |

## The disassembly

```text
00442b92  MOV EDI,[0x798ccc]             ; the count
00442b98  XOR EAX,EAX
00442b9a  TEST EDI,EDI / JLE 0x442bb6    ; no entry yet: go straight to the add
00442b9e  MOVZX ESI,word ptr [ECX+8]     ; the record's game id
00442ba2  MOV EDX,0x77bdfb               ; the first entry's +0x33
00442ba7  CMP word ptr [EDX],SI
00442baa  JZ 0x442c15                    ; a listed game has this id: do nothing
00442bac  ADD EAX,0x1
00442baf  ADD EDX,0x3b                   ; the next entry
00442bb2  CMP EAX,EDI / JL 0x442ba7
00442bb6  MOVZX EAX,word ptr [ECX+8]
00442bba  MOV EDX,EDI / IMUL EDX,EDX,0x3b
00442bbf  MOV word ptr [EDX+0x77bdfb],AX ; the new entry's +0x33, the game id
00442bc6  MOV dword ptr [EDX+0x77bdff],0 ; its +0x37
00442bd0  MOVZX EAX,word ptr [ECX+0x14]
00442bd4  MOV word ptr [EDX+0x77bdf9],AX ; its +0x31, the player count
00442bdb  LEA EAX,[ECX+0x1c]             ; the record's name
00442bde  LEA ESI,[EDX+0x77bdc9]         ; the entry's +1
00442be4  SUB ESI,EAX
00442be6  PUSH EBX
00442be7  MOV BL,byte ptr [EAX]
00442be9  MOV byte ptr [ESI+EAX],BL
00442bec  ADD EAX,0x1 / TEST BL,BL / JNZ 0x442be7   ; copy through the terminator
00442bf3  LEA EAX,[ECX+0x2c]             ; the record's description
00442bf6  LEA EDX,[EDX+0x77bdd9]         ; the entry's +0x11
00442bfc  SUB EDX,EAX
00442bfe  POP EBX
00442c00  MOV CL,byte ptr [EAX]
00442c02  MOV byte ptr [EDX+EAX],CL
00442c05  ADD EAX,0x1 / TEST CL,CL / JNZ 0x442c00
00442c0c  ADD EDI,0x1
00442c0f  MOV [0x798ccc],EDI             ; the count + 1
00442c15  POP EDI / POP ESI / RET
```

The two string copies are byte loops that stop after writing the terminating
zero, so an entry's name and description keep whatever the array held past
them when the new string is shorter. The offsets are relative to the entry
base: `0x77bdfb - 0x33` is `0x77bdc8`, `0x77bdc9` is `+1` and `0x77bdd9` is
`+0x11`, which is the layout `chatdlg.md:193` records.

The scan starts at `0x77bdfb`, the first entry's `+0x33`, and steps 0x3b, so
it compares the game id of each listed game against the record's `+8`. A match
jumps to the `RET` with the count untouched.

## The call site

XrefsTo on 2026-12-23 gives one entry:

| Site | Function | What it passes |
|---|---|---|
| `0x441635` | `bnet_poll` (`FUN_00441500`) | ECX the record `FUN_00449d50` returns, after `CMP dword ptr [ESI],EBX` at 0x441620 found its `+0` clear |

`bnet_poll` is the chat loop `chatdlg.md:213` describes. In state 3 it reads
the game-list record when its request id (`+4`) is set and differs from the
list's own id; a status of 0x33 or a set `+0` redraws the list
(`FUN_00442c20`), status 0x32 runs `FUN_00443130` and `FUN_004413e0(1)`, and
anything else adds the game here. The record is cleared afterwards
(`FUN_00449d60`).

## The bound

`bugs.md:146` (#140) records that neither add checks the count. The array runs
from `0x77bdc8` to the redraw's snapshot at `0x78a440`, 0xC678 bytes, which at
0x3b per entry is 1000 entries; a 1,001st game writes over the snapshot and
further ones run on into `0x798ab8`. The disassembly confirms it: the count at
`0x798ccc` is read, multiplied by 0x3b and used as an offset with no compare
against any limit.

## The oracle

`tools/emu/chatdlg_game_list_add.py` runs `FUN_00442b90` on game.exe against a
materialized array and count, both at the absolute addresses the function uses.
The array is filled with a sentinel and every entry's id is scripted, so the
scan's stop condition and the new entry's bytes are both observable. Fixed
cases cover an empty list, a list whose ids all differ, the matching id at the
first entry, at the last entry and in the middle, an empty name and description,
and a name shorter than the previous entry's so the old tail stays behind;
random cases re-roll the count, the ids, the strings and the record's words.

The record's `+0x1c` and `+0x2c` hold the two strings inline: the copy loops
read the bytes at those addresses themselves, and a read trace on the rig stops
at each string's terminating zero.

`--mutation-check` plants one defect per run: `scan_off_by_one`,
`match_returns_zero`, `id_offset_wrong`, `player_count_offset_wrong`,
`count_not_raised`, `name_offset_wrong`, `description_offset_wrong`,
`string_copy_stops_early` and `no_dedup_scan`. Each is caught by a fixed case,
so `--count 1` catches them too.

`FUN_00449d50` and `FUN_00449d60` have no `names.tsv` row yet; this doc cites
them by address.