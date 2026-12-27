# Loading the skill-tree back art (`FUN_004aa920`) — game.exe 1.14d

`FUN_004aa920` (`0x4aa920..0x4aa971`, 83 bytes, no arguments, plain
`RET`) is called once, from `FUN_00453d90` at `0x453d9a`:

```
004aa920  MOVZX EAX, byte ptr [0x007a0522] ; the class
004aa927  MOV ECX, EAX
004aa929  SHL ECX, 0x4
004aa92c  ADD ECX, EAX                     ; class * 0x11
004aa92e  LEA ECX, [ECX*0x2 + 0x724bf4]   ; 0x724bf4 + class * 0x22
004aa935  TEST ECX, ECX
004aa937  JNZ 0x004aa958                   ; zero would be fatal, line 0x88
004aa939  PUSH 0x88
004aa93e  CALL 0x00408090
004aa943  PUSH EAX
004aa944  PUSH 0x6cc837
004aa949  CALL 0x00408a60
004aa94e  ADD ESP, 0xc
004aa951  PUSH -0x1
004aa953  CALL 0x00681e09
004aa958  CALL 0x004520c0                  ; ECX still holds the +4 address
004aa95d  MOVZX ECX, byte ptr [0x007a0522]
004aa964  MOV EDX, ECX
004aa966  SHL EDX, 0x4
004aa969  ADD EDX, ECX
004aa96b  MOV dword ptr [EDX*0x2 + 0x724bf0], EAX
004aa972  RET
```

The class byte makes the fatal test unreachable: `0x724bf4 +
class * 0x22` is at most `0x724bf4 + 255 * 0x22`, never zero, so
the function always falls through to the load. The load
`FUN_004520c0` (`ui_dc6_load`, names.tsv) is called with ECX still
holding the `+4` address, and its answer goes into the slot at
`0x724bf0 + class * 0x22` — the `SPELLS\skltree_<c>_back` art for
the player's class (skill-tree.md).

## Oracle

`tools/emu/skltree_back_load.py` runs `FUN_004aa920` as game.exe
wrote it; only `FUN_004520c0` (plain `RET`) is hooked, logging the
ECX it is handed and returning a scripted cel pointer. The table is
filled with sentinels first, so the oracle checks that exactly one
slot changes. Fixed cases cover class 0, a middle class and class
255; random cases re-roll the class and the loaded value.
`--mutation-check` plants five defects in the model
(`store_base_wrong`, `stride_wrong`, `load_ecx_wrong`,
`value_from_class` and `load_skipped`). Verified 2026-12-26: 200
cases at the default count, and `--mutation-check` at the default
count and at `--count 1` on seeds 777 and 4242, each mutant caught.
No MPQs are read.

`ui_state.py` only stubbed `FUN_004aa920`; this oracle runs it for
real.
