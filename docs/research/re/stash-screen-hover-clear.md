# The stash screen handled, then the hover state dropped `FUN_00489ce0`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the disassembly of
`0x489ce0..0x489d61` with `objdump -d`, 2026-12-09.

```text
00489ce3 CMP DWORD PTR ds:0x7bcbf0,0xc          ; menu.md: panel state 0xc is the stash
00489cea JNE  0x489d60                          ; any other mode: straight to the epilogue
00489cec MOV EAX,[EBP+8] / PUSH EAX            ; the record
00489cf3 MOV DWORD PTR [EAX+0x18],0x1          ; handled
00489cfa MOV DWORD PTR [EAX+0x1c],ESI (0)      ; result
00489cfd CALL FUN_00420290                     ; marks the message handled and hands it on
00489d02 LEA ECX,[ESI+5] / CALL ui_flag_get    ; index 5, the chat edit box (net-packets.md)
00489d0c JNE  0x489d5f                          ; the box is open: nothing else runs
00489d12 LEA ECX,[ESI+0x19] / EDX 1 / PUSH 0 / CALL FUN_00455f20   ; the stash panel routine, ret 0x4
00489d1c EDX 0x12 / CL 0x4f / PUSH 0 x2 / CALL FUN_00478600        ; C->S 0x4f sub-action 0x12, ret 0x8
00489d26 OR EAX,-1 -> six dwords 0x721e3c..0x721e50 := -1
00489d47 DAT_007bcbe4, DAT_007bcbe8, DAT_007bcbf4, DAT_007bcbf8 := 0
```

A hundred and thirty-two bytes, one stack argument (ret 0x4), two conditions and three callees. The panel state
compare picks the stash — menu.md records `DAT_007bcbf0` = 0xc coming from `FUN_00489e00` when the stash opens,
menu.md also ties UI id 0x19 to that same open path.

The `jne` at `0x489d0c` jumps to the epilogue, so a record arriving with the chat box open is still marked
handled and nothing else changes: no panel call, no packet, and neither the highlight box nor the hovered-item
globals move. Both writes are inside that branch, and the highlight gets `-1` from `or eax,-1` whatever
`FUN_00478600` returns — the same idiom panel-mode-state-reset.md records for `panel_mode_state_reset`.

```sh
cd tools/emu
.venv/bin/python stash_screen_hover_clear.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00489ce0` | `stash_screen_hover_clear` | One stack argument (ret 0x4), a message record. When `DAT_007bcbf0` equals `0xc` it sets `+0x18` = 1 and `+0x1c` = 0, calls `FUN_00420290(record)`, then with UI flag 5 clear calls `FUN_00455f20(0x19, 1, 0)` and `FUN_00478600(0x4f, 0x12, 0, 0)` and leaves six dwords from `0x721e3c` through `0x721e50` at `-1` with `DAT_007bcbe4`, `DAT_007bcbe8`, `DAT_007bcbf4` and `DAT_007bcbf8` at 0. XrefsTo: no direct call site (measured 2026-12-09) | no counterpart found in the tree |

## What belongs to it

The four globals zeroed here are the ones char-panel.md reads while describing an item under the cursor
(`DAT_007bcbf4` together with `DAT_007bcbe4` nonzero when `FUN_00487000` finds a hand), and the six dwords from
`0x721e3c` are the box that hover writes as its centre x and top/bottom. So this handler is what leaves the
stash screen without a highlighted or hovered item, whether it arrives by a message record or after the panel
routine has run.

`FUN_00455f20` validates ECX against 0x26 before doing anything (its prologue at `0x455f29`) and returns with
`ret 0x4`; menu.md shows it driving each panel's open and close, including the chat box at index 5. The packet
send is documented elsewhere by its sub-action: net-packets.md reads `FUN_00478600` for C->S 0x4f with 2 (trade
close), 4 (trade accept) and 8 (gold). This one passes 0x12, which no page in docs/research/re/ names yet.

## Oracle

`tools/emu/stash_screen_hover_clear.py` hooks the three callees — recording the offsets, the UI id with its
action and stack dword for the panel routine, and the opcode with its sub-action for the send — then reads back
the record's two fields, the six highlight dwords and the four hovered globals. `FUN_00455f20` returns 1 so a
caller reading it sees a success; the send's return value cannot matter here because of the `or eax,-1`.

Cases pair panel mode 0xc with the chat flag clear and set against refusals on 0xa, 0xd and 0xe. Eight mutants
are planted: a gate widened to also accept 0xd, the handled write dropped, the result stored as 1, the notify
dropped, action 0 passed to the panel routine instead of 1, the packet send dropped, the highlight box left
untouched and the hovered globals left untouched. Each is caught at `--count 1` as well as on the default run.