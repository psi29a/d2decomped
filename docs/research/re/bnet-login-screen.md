# FUN_00435330 — `bnet_login_screen`

The realm and login screen. frontend-menu-table.md:139 has BATTLE.NET (record
0xa, 0x11 with the expansion) reach it through `0x435d30` with mode 1, and
frontend-menu-table.md:147 has OTHER MULTIPLAYER's OPEN BATTLE.NET
(`0x435d10`, mode 3) reach it the same way; frontend-mainmenus.md:273
sends a finished new account back to it and frontend-mainmenus.md:345 a
finished email change. frontend-char-enter.md:21 names the interface method at
`DAT_0077abf0+0x68` (the realm front-end table) that the screen calls first.
`XrefsTo 0x435330` on 2026-12-18 lists nine sites.

## Shape

Read from `0x435330..0x435578`, 2026-12-18.

```text
no arguments, plain RET — EBP frame, a 0x400 local at [ebp-0x400]
00435342  DAT_00779954 = 1, then the method at [DAT_0077abf0]+0x68
00435350  a zero answer -> the realm block at 0x435362
00435354  otherwise FUN_0043b840 (frontend_flag_77ac08_get)
0043535b  a zero flag -> the body at 0x435374
0043535d  otherwise FUN_0043b9a0 (the disconnect) falls into 0x435362
00435362  the realm block: FUN_004336c0 (the title), then FUN_0043bf60
          (the connecting box); a zero answer goes to the epilogue
00435374  the body: DAT_0077958c, DAT_00779334, DAT_007795a8 and
          DAT_00779594 cleared, then FUN_0043c4f0 (tear down the last
          screen)
00435392  records 0x15 and 0x16 through FUN_0042f430; record 0x1a takes the
          string 0x1468 as its text
004353c5  record 0x1b takes the string 0x1469 the same way
004353e4  FUN_00408f20 (the expansion test); a zero answer adds record 0x1f
          with the string 0x1454
0043540d  record 0x20 with the string 0x1455
0043542f  record 0x22 becomes DAT_0077958c, the account box
0043546a  record 0x23 becomes DAT_00779334, the password box
004354a5  FUN_00414e50("Diablo II", "Last BNet", 0, local, 0x400)
004354c1  1 -> FUN_004ffe10(account box, local) and the password box is
          pushed; otherwise the account box is pushed. Either way
          FUN_004f91c0 takes one stack word
004354e4  FUN_004fddd0 twice: (account, password) then (password, account)
00435506  records 0x24, 0x25 and 0x26, the 0x26 handle into DAT_00779594,
          then record 0x27, then FUN_004306c0
00435538  DAT_00779980 nonzero -> record 0x28 with the string 0x2b62
0043555f  FUN_00514d80 nonzero -> FUN_005148f0(1), the frontend playlist
00435573  the epilogue: POP ESI, MOV ESP,EBP, POP EBP, RET
```

The two texts of records 0x1a and 0x1b come from `FUN_00524a30` and go in with
`FUN_004fd060`; the two lines of records 0x1f and 0x20 come from the same
resolver and go through `FUN_004fc9b0` with three pushed zeros
(char-create-table.md:340 records that form, frontend-menu-table.md draws the
title-screen lines with it). The account box gets `editbox_set_48Kind` with
0x10, `editbox_set_26cKind` with the callback 0x433be0 and
`editbox_set_filterKind` with 0x42fde0 (`sevt_char_classify`); the password
box gets 0xd, the same callback and the filter 0x42fe60. frontend-mainmenus.md
reads those three globals as the account (`DAT_0077958c`), the password
(`DAT_00779334`) and the verify box (`DAT_007795a8`).

## The stored name

`FUN_00414e50` reads `Diablo II\Last BNet` into the frame local (five stack
words, `ret 0x14`; the value string at 0x6d4c6c is "Last BNet"). A 1 answer
widens that local into the account box with `editbox_set_narrow`
(`FUN_004ffe10`) and focuses the password box; a 0 answer leaves the account
box empty and focuses it. `focus_control_set` (`FUN_004f91c0`) takes the box
as its one stack word, and `editbox_pair_link` (`FUN_004fddd0`) is then run on
both orders of the pair.

The record at 0x26 is the one stored into `DAT_00779594`: the store at
`0x435529` sits after `MOV ECX,0x27` and before the `CALL` at `0x43552e`
(`a3 94 95 77 00` then `e8`), so record 0x27's handle is dropped.

## The callers

| call site | caller |
| --- | --- |
| `00435b7b` | `d2d_frontend_screen_run` (`FUN_004359d0`) |
| `00435c0a` | `d2d_frontend_screen_run` (`FUN_004359d0`) |
| `00436919` | `FUN_00436910` (the new account's OK, frontend-mainmenus.md:270) |
| `004370b0` | a site Ghidra leaves outside a function |
| `0043782f` | `FUN_00437730` (CHANGE EMAIL's SEND, frontend-mainmenus.md:331) |
| `0043bd3a` | `bnet_message_box` (`FUN_0043b9f0`), a data reference |
| `0043bd6e` | `bnet_message_box` (`FUN_0043b9f0`), a data reference |
| `0043bccc` | `bnet_message_box` (`FUN_0043b9f0`), a data reference |
| `0043bdd9` | `bnet_message_box` (`FUN_0043b9f0`), a data reference |

## The oracle

`tools/emu/bnet_login_screen.py` puts a fake object at `DAT_0077abf0` whose
`+0x68` slot is a stub, so the interface method is answered from the case.
Record handles come back as 0x1000 plus the record id and each string id gets
one heap buffer holding `tbl<id>`, so the text the body writes shows in the
call log. The five globals start at 0xDEAD0000, which separates a cleared box
from one the clears skip. The ESP read inside the registry call and inside
`FUN_004306c0` pins the two stack-word counts (`ret 0xc` for the line write,
`ret 4` for the focus). The observables are the ordered calls, the five
globals, those two ESP samples, ESP and EIP. Sixty-five planted model defects
are checked: the method gate, the flag word and the flag gate, the disconnect,
the title and the connecting box answer, the four clears, the teardown, the
record order, each record and string id, the expansion branch, the two line
blocks and their three zeros, the account and password box setup (the store,
the kind value, the callback and the filter), the registry read's key, value
and size, its answer gate, the narrow set, the focused box, the two links and
their order, the tail records, the 0x26 store, the extra-record gate and the
playlist gate and argument. The method hook requires `DAT_00779954` to read 1
at the `0x435350` call, matching the store at `0x435342`; the tear-down hook
requires the four cleared boxes to read 0 at the `0x435374` path.

Checked with `cd tools/emu && .venv/bin/python bnet_login_screen.py --exe
/path/to/game.exe --mutation-check` on 2026-12-18: the default 200-case run and
the fixed set alone at `--count 1` both catch the 65 mutants; `--count 1` runs
the 14 fixed cases, not 200.