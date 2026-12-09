# A cube-screen message drops the hover state and asks to close `FUN_0048a3e0`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the disassembly of
`0x48a3e0..0x48a45c` with `objdump -d`, 2026-12-09.

```text
0048a3e3 CMP DWORD PTR ds:0x7bcbf0,0xe           ; menu.md: the cube panel's mode
0048a3ea JNE  0x48a45b                           ; any other mode: straight to the epilogue
0048a3ec MOV EAX,[EBP+8] / PUSH EAX             ; the record
0048a3f3 MOV DWORD PTR [EAX+0x18],0x1           ; handled
0048a3fa MOV DWORD PTR [EAX+0x1c],ESI (0)       ; result
0048a3fd CALL FUN_00420290                      ; marks the message handled and hands it on
0048a402 LEA ECX,[ESI+1] / CALL FUN_004538d0    ; UI state 1, the inventory panel (net-packets.md:1063)
0048a40c JNE  0x48a447                           ; an open inventory keeps the highlight
0048a40e OR EAX,-1 -> six dwords 0x721e3c..0x721e50 := -1
0048a42f DAT_007bcbe4, DAT_007bcbe8, DAT_007bcbf4, DAT_007bcbf8 := 0
0048a447 MOV ECX,5 / CALL ui_flag_get           ; UI flag 5, the chat edit box (net-packets.md:757)
0048a453 JNE  0x48a45b                           ; the box is open: no close request
0048a456 CALL FUN_0048a050                      ; shuts UI 0x1a and sends C->S 0x4f {0x17} (menu.md)
```

One hundred and twenty-seven bytes, one stack argument (ret 0x4), two independent conditions. `FUN_004538d0`
reads the same word table as `ui_flag_get` (`DAT_007a27c0`), validating the index below 0x26 first; for index 1
it returns what `ui_flag_get(1)` would, and net-packets.md ties that panel to the inventory. The hover writes
depend on it alone: an open inventory leaves the highlight box in place while the close request still goes out,
and a shut chat box with an open inventory drops the highlight without closing anything.

```sh
cd tools/emu
.venv/bin/python cube_screen_close_request.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0048a3e0` | `cube_screen_close_request` | One stack argument (ret 0x4), a message record. When `DAT_007bcbf0` equals `0xe`: sets `+0x18` = 1 and `+0x1c` = 0, calls `FUN_00420290(record)`, then reads UI state 1 through `FUN_004538d0` — with it clear, six dwords from `0x721e3c` through `0x721e50` are left at `-1` and `DAT_007bcbe4`, `DAT_007bcbe8`, `DAT_007bcbf4`, `DAT_007bcbf8` at 0 — then calls the argumentless `FUN_0048a050()` when UI flag 5 is clear. XrefsTo: no direct call site (measured 2026-12-09) | no counterpart found in the tree |

## What belongs to it

`cube_screen_record_handled` (`FUN_0048a3b0`) is this function's first three instructions on their own, and
`cube_screen_region_pick` (`FUN_0048a0f0`) shares its gate while doing the rectangle pick instead. The six
highlight dwords and the four hovered globals are what char-panel.md reads for an item under the cursor, and
`stash_screen_hover_clear` clears the same ten words from a stash-screen message; here that drop sits behind the
inventory flag rather than a mode test.

`FUN_0048a050` is documented in menu.md as the cube's close: it shuts UI 0x1a and sends C->S 0x4f with `{0x17}`
once, guarded by `DAT_007bcc54`, with its own oracle in tools/emu/storage_close.py.

## Oracle

`tools/emu/cube_screen_close_request.py` hooks the notify plus `FUN_004538d0` and `FUN_0048a050`; the first stand-in
returns what the real callee would have loaded from the flag table for the index it was handed, so the caller's
branching stays faithful while the packet layer stays out of reach. It reads back the record's two fields, the six
highlight dwords and the four hovered globals.

Cases take the cross product of panel mode 0xe with both flags clear and set, against refusals on 0xd and 0xf.
Nine mutants are planted: a gate widened to also accept 0xd, the handled write dropped, the result stored as 1,
the notify dropped, the inventory test inverted, the chat flag test dropped, the close call dropped, and each of
the two hover writes left untouched. Each is caught at `--count 1` as well as on the default run.