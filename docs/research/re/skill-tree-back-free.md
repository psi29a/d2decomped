# UI: the current class's skill-tree background cel free (`FUN_004aa980`) — game.exe 1.14d

`FUN_004aa980` (`0x4aa980..0x4aa9b7`, 56 bytes, no arguments, plain `RET`)
is called from `FUN_00453de0` at `0x453dea` and from `FUN_00456d80` at
`0x456dff`:

```
004aa980  MOVZX EAX, byte ptr [0x007a0522]    ; the character class
004aa987  MOV ECX, EAX
004aa989  SHL ECX, 0x4
004aa98c  ADD ECX, EAX                         ; class * 0x11
004aa98e  MOV ECX, dword ptr [ECX*2 + 0x724bf0] ; the slot
004aa995  TEST ECX, ECX
004aa997  JZ 0x004aa9b7
004aa999  CALL 0x00478a00                      ; fastcall ECX the cel
004aa99e  MOVZX EAX, byte ptr [0x007a0522]    ; the class byte, re-read
004aa9a5  MOV EDX, EAX
004aa9a7  SHL EDX, 0x4
004aa9aa  ADD EDX, EAX
004aa9ac  MOV dword ptr [EDX*2 + 0x724bf0], 0x0
004aa9b7  RET
```

The slot is `0x724bf0 + class * 0x22`, the per-class table
`FUN_004aa920` loads `Spells\skltree_<class>_back` into (skills.md). When
the slot is non-zero it is freed through `FUN_00478a00`, and the clear
recomputes the slot from the class byte read again after the call: a
callee that changed the class byte would make the clear land on a
different slot, leaving the freed one set.

## Oracle

`tools/emu/skill_tree_back_free.py` runs the function as game.exe wrote
it and hooks only `FUN_00478a00`. Fixed cases cover a full slot, an empty
slot, class 0 and class 15, and a callee that moves the class byte to
another slot during the free; afterwards the call log and the sixteen
slots are compared against a model. `--mutation-check` plants five
defects in the model (`gate_dropped`, `not_cleared`, `free_arg_wrong`,
`index_not_reread`, `clear_wrong_slot`). Verified 2026-12-25: 200 cases
at the default count, and `--mutation-check` at the default count and at
`--count 1` on seeds 777 and 4242, each mutant caught. No MPQs are read.

`ui_state.py` only hooked `FUN_004aa980` in its callee list; this oracle
runs it for real.
