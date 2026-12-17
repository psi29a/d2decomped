# FUN_006b9730 — `smack_vertex_color`

The vertex-colour setter video-drivers.md lists for the Smack driver: "a vertex's
colour (ECX the vertex, EDX's low byte the light row, the alpha argument): as
`FUN_0050dbe0`, at `+0x10`" — the same shape as the twin at +8 documented there
(`0xff000000 | T[row][b5a] << 16 | T[row][b58] << 8 | T[row][b59]`), except the
alpha arrives as a stack argument instead of 0xff. tile-shadow-perspective-blit.md
reads it from the tile walk: "FUN_006b9730 writes the palette dword at slot+0x10",
with alpha in the top byte because the MOV DH runs before the shifts.

## The disassembly (0x6b9730..0x6b9774, fastcall + one stack word, RET 4)

| Address   | Instruction                              | Reading                                             |
|-----------|------------------------------------------|-----------------------------------------------------|
| 0x6b9733  | `MOVZX EAX,DL`                           | the light row: only EDX's low byte                  |
| 0x6b9736  | `MOVZX EDX,[0x97173a]`                   | the first selector byte                             |
| 0x6b973d  | `SHL EAX,8` / `ADD EAX,0x971740`         | the row's base inside the colour table              |
| 0x6b9745  | `MOVZX EDX,[EDX+EAX]`                    | T[row][sel_3a]                                      |
| 0x6b9749  | `MOV DH,[EBP+8]`                         | the alpha argument into DX's high byte              |
| 0x6b9754  | `MOVZX ESI,[ESI+EAX]`                    | T[row][sel_38], via the selector at 0x971738        |
| 0x6b9758  | `SHL EDX,8` / `OR EDX,ESI`               | alpha<<16 \| T3a<<8 \| T38                          |
| 0x6b9764  | `MOVZX EAX,[ESI+EAX]`                    | T[row][sel_39], via the selector at 0x971739        |
| 0x6b9768  | `SHL EDX,8` / `OR EDX,EAX`               | alpha<<24 \| T3a<<16 \| T38<<8 \| T39               |
| 0x6b976d  | `MOV [ECX+0x10],EDX`                     | the vertex's colour slot                            |
| 0x6b9772  | `RET 4`                                  | EAX still holds T[row][sel_39]                      |

The selectors at 0x971738/39/3a are the copies `FUN_006b9710` loads from the
driver record (video-drivers.md: "slot +0x78: as FUN_0050dbc0, into 0x97173a,
0x971738, 0x971739"); the table itself is the 256×256 one at 0x971740 that
`FUN_006b96c0` fills with row a column b = a × b / 255. ESI is pushed and restored;
the answer in EAX is whatever the last lookup left — the callers ignore it.

## The oracle

`tools/emu/smack_vertex_color.py` writes the three selector bytes and fills the
64 KiB table with a deterministic pattern before each run, then models the lookups:
fixed cases cover a normal row, high bits of EDX that must be ignored, a zero alpha
and row 255; random cases bend the row, the alpha and the incoming upper bytes. Five
planted defects — the alpha merged low, two selector columns swapped, a wrong row
stride, the base off by one and a zeroed answer — each diverge on a fixed case at
both `--count 60` and `--count 1`. The decoy at +0x0c must not move.