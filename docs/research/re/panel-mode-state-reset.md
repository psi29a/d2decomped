# Panel-mode message clears the stored UI, cursor and mouse state `FUN_00488910`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the disassembly of
`0x488910..0x4889d0` with `objdump -d`, 2026-12-09. `XrefsTo 0x488910` lists no direct call site; a
handler installed in a table reaches it, as for the sibling panel handlers. The callees are already
named or documented elsewhere: `ui_flag_get` (`FUN_00453a90`, client-frontier.md), `client_player`
(`FUN_00463dd0`, collision.md), `FUN_004b3ed0` (menu.md: shuts UI 0xc then 8) and `FUN_00420290`.

```sh
cd tools/emu
.venv/bin/python panel_mode_state_reset.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00488910` | `panel_mode_state_reset` | One stack argument (ret 0x4), a message record. Runs when the panel-mode global `DAT_007bcbf0` is one of 1, 2, 3, 4 or 9 **and** `ui_flag_get(5)` returns 0: clears `DAT_007bcbe0`, puts the item behind `client_player()[0x60]` into the cursor slot through `FUN_00468070`, marks the record handled, then clears `DAT_007bce9c`, runs the UI shut, leaves six dwords at `-1` and zeroes six more. XrefsTo: 0 sites (measured 2026-12-09) | no counterpart found in the tree |

## The disassembly

```text
00488910 MOV EAX,[0x7bcbf0] ; then five compares against 1, 2, 3, 4 and 9
0048892f JNE 0x4889c9       ; a panel mode outside that set leaves everything alone
00488935 MOV ECX,0x5 / CALL ui_flag_get      ; names.tsv: [0x7a27c0 + index * 4]
0048893f TEST EAX,EAX / JNE 0x4889c9        ; a set flag also leaves everything alone
00488948 XOR ESI,ESI / MOV [0x7bcbe0],ESI   ; zero from here on is ESI
00488950 CALL client_player / MOV EAX,[EAX+0x60] / PUSH EAX
00488959 CALL FUN_0063c1e0                  ; [obj] == 0x1020304 -> [obj + 0x20], else 0
0048895e MOV ECX,EAX / CALL FUN_00468070    ; stores the pointer in the cursor item slot
00488969 MOV [EBP+8 + 0x18],1 / MOV [...+0x1c],ESI
00488973 CALL FUN_00420290                  ; the record, as handled
00488978 MOV [0x7bce9c],ESI
0048897e CALL FUN_004b3ed0 / OR EAX,-1      ; menu.md: shuts UI 0xc then 8
004889aa..004889c3 MOV [0x721e3c..0x721e50],EAX   ; six dwords left at -1 by the OR
00488986..004889a4 MOV [0x7bca4c/0x7bcbd8/0x7bcbe4/0x7bcbe8/0x7bcbf4/0x7bcbf8],ESI
004889c9 POP EBP / RET 0x4
```

## Two tests, and what the OR settles

The panel-mode global is the one item-names.md reads as "an NPC's store panel is open" over modes 1..9
and char-panel.md calls panel mode 4; this function accepts a subset of it, 1, 2, 3, 4 and 9. `ui_flag_get`
takes its index in ECX with no bounds check, so index 5 here reads `0x7a27d4`, one dword per flag.

Both tests must pass for the body to run, and the panel-mode compare comes first: a mode outside the set
produces no call, while an accepted mode with a set flag still calls `ui_flag_get` and then stops.
The oracle keeps both shapes as separate cases because the trace differs.

The `or eax,-1` at `0x488983` feeds six dwords at `0x721e3c` through `0x721e50`, so whatever
`FUN_004b3ed0` returns, those six end up `-1`. That is why one fixed case hands the callee a nonzero value
while the body runs: without it, a misreading that cleared them to 0 would go unnoticed among those cases.

## The item behind the cursor slot

`client_player()[0x60]` reaches `FUN_0063c1e0`, which compares the object's first dword against
`0x1020304` and returns `[obj + 0x20]` when it matches, or zero when it does not. The pointer then goes to
`FUN_00468070`, which client-frontier.md documents as storing its ECX argument at `DAT_007a6abc`, the
cursor item slot that other callers test for occupancy. Nothing in this function reads that slot back, so
the observation is the pointer passed on; the oracle stands in a fake object whose tag and `+0x20` field it
controls to make both outcomes of the tag compare visible.

## Oracle

`tools/emu/panel_mode_state_reset.py` runs the function with its six callees replaced by recording
stand-ins, so the observations are which calls ran and in what order, the pointer handed to `FUN_00468070`,
the two record fields, the pointer passed to `FUN_00420290` and each global it clears. Each watched dword
starts at a sentinel value so a write that did not happen stays visible, and the panel-mode global is written
per case.

Fixed cases cover panel modes 0 through 9 plus `0xA` and `0xE`, both flag results, both outcomes of the tag
compare and two cases where the callee returns a value while the body runs; random cases draw the four
fields together. Four mutants are planted — mode 5 let through the gate, the flag test's sense reversed, the six
dwords cleared to 0 instead of `-1`, and the handled write left out — each caught at `--count 1` as well as
on the default run.

Two mistakes of mine surfaced here and are worth recording: my first expectation dropped the `flag_get` call
for accepted-but-refused modes, and the nonzero callee return was tied to a flag value that also blocked the
body, so the `-1` mutant initially had no case that could catch it. Both were cases of modelling the wrong
path rather than the binary misbehaving.