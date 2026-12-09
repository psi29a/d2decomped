# A key-down record runs the panel routine unless it is a repeat `FUN_00489d70`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the disassembly of
`0x489d70..0x489d9b` with `objdump -d`, 2026-12-09.

```text
00489d70 PUSH EBP / MOV EBP,ESP / PUSH ESI
00489d74 MOV ESI,[EBP+8]                        ; the record
00489d77 TEST DWORD PTR [ESI+0xc],0x40000000    ; bit 30 of the +0xc dword: the key's auto-repeat bit
00489d7e JNE  0x489d85                          ; a repeat skips the panel routine
00489d80 CALL FUN_00468f00                      ; argumentless, the caller pops nothing for it
00489d85 PUSH ESI
00489d86 MOV DWORD PTR [ESI+0x18],0x1           ; handled
00489d8d MOV DWORD PTR [ESI+0x1c],0x0           ; result
00489d94 CALL FUN_00420290                      ; marks the message handled and hands it on
00489d99 POP ESI / POP EBP / RET 0x4
```

Forty-six bytes, one stack argument (ret 0x4). controls.md:196 reads bit 30 of a key message's lParam as the
auto-repeat flag that game.exe drops on held keys, and net-join.md documents two neighbours testing the same bit
on the record's +0xc word (`FUN_0044d0a0`/`FUN_0044d0d0`, `FUN_0044d360`).

The field writes and the notify are unconditional: a repeat arrives, is marked handled with a zero result, and
the panel routine is skipped. That combination separates this handler from `panel_key_nonrepeat_action`
(`FUN_00488ec0`), which gates the same bit behind a panel-mode test on `DAT_007bcbf0` and stores 1 in the
result field where this one clears it.

```sh
cd tools/emu
.venv/bin/python key_down_ui_action.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00489d70` | `key_down_ui_action` | One stack argument (ret 0x4), a message record. Calls the argumentless `FUN_00468f00` when bit 30 of the record's `+0xc` word is clear, then sets `+0x18` = 1 and `+0x1c` = 0 and calls `FUN_00420290(record)`. No panel-mode gate and no global read. XrefsTo: no direct call site (measured 2026-12-09) | no counterpart found in the tree |

## What belongs to it

`FUN_00468f00` is unnamed; panel-key-nonrepeat-action.md describes what it does — it asks `client_player`
(`FUN_00463dd0`) for `[player + 0x60]` and hands that to `FUN_0063bde0`, which is the slot lookup char-panel.md
uses for the item in a body-slot box. What the two callers differ in is when it runs: here on any non-repeat key
record, there only while the panel state is 1, 2, 3, 4 or 9.

`grep -n "call.*0x489d70"` over an `objdump -d` dump of the binary (one pass, 2026-12-09) lists no direct call
site, so a table of handler pointers reaches it as with the other message handlers in this range.

## Oracle

`tools/emu/key_down_ui_action.py` hooks `FUN_00468f00` and `FUN_00420290`, recording which ran and on which
record, then reads both record fields back from a block whose other words hold a sentinel. Cases cycle the
+0xc word over clear, repeat-only, repeat plus low bits, sentinel with bit 30 cleared and one with it set; four
mutants are planted — the repeat test dropped, the handled write dropped, the result stored as 1 and the notify
dropped. Each is caught at `--count 1` as well as on the default run.