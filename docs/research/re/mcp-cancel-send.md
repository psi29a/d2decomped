# The MCP 0x13 cancel send, `FUN_0043f850`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x43f850 0x43f880`, `Disasm 0x44aa80 0x44aaa4`, `Disasm
0x4438c0 0x4438d0` and `XrefsTo 0x43f850` on 2026-12-22. The oracle is
`tools/emu/mcp_cancel_send.py`; it runs game.exe's own code with the sender
hooked and set_798f7c running for real:

```sh
cd tools/emu && .venv/bin/python mcp_cancel_send.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0043f850` | `mcp_cancel_send` | Eighteen bytes: calls the MCP 0x13 sender FUN_0044aa80, then set_798f7c (FUN_00449e50) with a pushed zero that clears the create queue flag at DAT_0x798f7c, and answers a fixed 1; plain `RET`, no stack arguments, then `cc` padding up to 0x43f870 | no counterpart found in d2d (not compared) |

## The eighteen bytes

```
CALL 0x0044aa80                ; e8 2b b2 00 00   the MCP 0x13 sender
PUSH 0x0                       ; 6a 00
CALL 0x00449e50                ; e8 f4 a5 00 00   set_798f7c, RET 4
MOV EAX,0x1                    ; b8 01 00 00 00
RET                            ; c3
```

The sender FUN_0044aa80 (Disasm 0x44aa80..0x44aaa4 on 2026-12-22) publishes a
zero as the result word under FUN_00449bf0 (publish_arg_79929c, names.tsv —
"Copy the stack argument to 0x79929c and EAX"), stores a single byte 0x13 in its
frame and hands that byte, length 1 and the object at DAT_0x798fb4 — the realm
connection realm_peer_name and mcp_poll_dispatch describe — to FUN_006bc8a0;
chatdlg.md:332 names it "MCP 0x13" there. The second callee is set_798f7c
(names.tsv — "Stores its stack argument in DAT_00798f7c (RET 4), the create
queue flag; FUN_0043f850 ... pass[es] 0"), and the pushed zero is that word, so
the create queue flag clears. Disasm 0x449e50..0x449e70 on 2026-12-22 confirms
the store `MOV [0x798f7c],EAX` of the stack argument. The wrapper answers a
fixed 1 with no registers touched but EAX.

## The callers

chatdlg.md:288 reads "CANCEL (`0x4438c0`) sends MCP 0x13 (`FUN_0043f850`)";
Disasm 0x4438c0..0x4438d0 on 2026-12-22 shows the CALL at 0x4438c5 between two
other calls, and chatdlg.md:332 lists that site in its caller column. The other
site XrefsTo finds (2026-12-22) is `0x445a4d` in create_game_activate
(FUN_004456d0, names.tsv — the create-game panel handler), matching the same
row.

## The oracle

The rig hooks FUN_0044aa80 (the sender pops no stack args) and records the
event there — the entry-ESP offset (-4: the call's own return word) and that
return word (0x43f855) — while set_798f7c runs for real, so the observable flag
word is the store itself. It also checks EAX on the way out (the fixed 1,
whatever the send answered), a scratch buffer nothing may touch, DAT_0x798f7c's
old word being replaced by zero, the caller's return word at the entry `ESP`,
and the registers, ESP and EIP. Three fixed cases seed old flag words apart from
zero and give the send answers other than 1 or zero; random cases add colliding
values.

`--mutation-check` plants 16 defects in the model: `send_not_called`,
`esp_off_by_four_at_send`, `ret_word_clobbered`, `final_eax_is_zero`,
`eax_keeps_send_answer`, `flag_keeps_old_value`, `store_arg_is_one`,
`ebx_is_zero`, `ecx_not_kept`, `edx_is_zero`, `esi_not_kept`, `edi_is_zero`,
`ebp_is_zero_final`, `entry_word_missing`, `esp_off_by_four_after` and
`heap_written`; the run catches each of them at the default count and at
`--count 1` (both runs on 2026-12-22).