# ENGINE: a COF layer's draw effect (`FUN_004db140`) — game.exe 1.14d

`FUN_004db140` (`0x4db140..0x4db17f`, 64 bytes, fastcall ECX header, EDX
layer id, plain `RET`) is called once, from `FUN_00470ec0` at `0x4712d0`,
when a layer is transparent:

```
004db140  TEST ECX, ECX
004db142  JNZ 0x004db14a
004db144  MOV EAX, 0x5                     ; null header: default
004db149  RET
004db14a  CMP EDX, 0x10
004db14d  JGE 0x004db144                   ; id at or above 16 (signed): default
004db14f  PUSH ESI
004db150  MOV ESI, ECX
004db152  MOVZX ESI, byte ptr [ESI]        ; the record count
004db155  ADD ECX, 0x1c                    ; the first layer record
004db158  XOR EAX, EAX
004db15a  TEST ESI, ESI
004db15d  JLE 0x004db171                   ; zero count: default
004db160  MOVZX EDI, byte ptr [ECX]        ; the record's id
004db163  CMP EDI, EDX
004db165  JZ 0x004db179
004db167  ADD EAX, 0x1
004db16a  ADD ECX, 0x9                     ; the next 9-byte record
004db16d  CMP EAX, ESI
004db16f  JL 0x004db160
004db171  MOV EAX, 0x5                     ; no match: default
004db179  MOVZX EAX, byte ptr [ECX + 0x4]  ; the draw effect
```

A layer record is 9 bytes from `+0x1c`: id, shadow, selectable,
transparent, draw effect, weapon class. The first record whose id byte
equals EDX gives byte `+4`; a null header, an id at or above 16 (signed,
so a negative id never matches), a zero count or no match gives 5. This
is the fourth of the GfxUtil layer lookups (`FUN_004db050` byte 3,
`FUN_004db090` byte 1, `FUN_004db0d0` byte 2), with a default of 5
instead of 0.

## Oracle

`tools/emu/cof_layer_effect.py` runs the function as game.exe wrote it;
it touches no callee, so nothing is hooked. Fixed cases cover a null
header, a zero count, ids at and above the bound, first and duplicate
matches, and an absent layer. `--mutation-check` plants five defects in
the model (`default_wrong`, `guard_dropped`, `byte_wrong`, `last_match`,
`count_plus_one`). Verified 2026-12-25: 200 cases at the default count,
and `--mutation-check` at the default count and at `--count 1` on seeds
777 and 4242, each mutant caught. No MPQs are read.

`cof_effects.py` only mentioned `FUN_004db140` in its docstring; this
oracle runs it for real.
