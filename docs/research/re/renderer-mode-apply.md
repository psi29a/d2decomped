# Applying the renderer mode: FUN_004f9060

`FUN_004f9060` (name `renderer_mode_apply`) takes one stack argument, the
mode, and returns nothing. It stores the mode into `DAT_007d55b8`, calls
`FUN_004f6080` (renderer_after_cutscene) with it, and when the mode is 1 it
also resets the sprite cache and runs one graphics pass. The mode 1 case is
the post-cinematic reinitialization; the cinematic caller passes 1
(cinematic_play's evidence row: "the cutscene setup (d2d_renderer_cutscene_setup)
and FUN_004f9060(1)").

## Disassembly (0x4f9060..0x4f9098, measured 2026-12-17)

```asm
004f9060  PUSH EBP
004f9061  MOV EBP,ESP
004f9063  PUSH ESI
004f9064  MOV ESI,dword ptr [EBP + 0x8]   ; mode
004f9067  CMP ESI,0x1
004f906a  MOV dword ptr [0x007d55b8],ESI  ; DAT_007d55b8 = mode
004f9070  JNZ 0x004f9078
004f9072  PUSH ESI
004f9073  CALL 0x005ffe30                 ; spritecache_reset(mode)
004f9078  PUSH ESI
004f9079  CALL 0x004f6080                 ; renderer_after_cutscene(mode)
004f907e  CMP ESI,0x1
004f9081  POP ESI
004f9082  JNZ 0x004f9097
004f9084  PUSH 0x0                        ; arg3
004f9086  PUSH 0x7d000                    ; arg2
004f908b  PUSH 0x800000                   ; arg1
004f9090  PUSH 0x0                        ; arg0
004f9092  CALL 0x005ffd40                 ; the graphics pass
004f9097  POP EBP
004f9098  RET 0x4
```

## Callees

- `FUN_005ffe30` (spritecache_reset) runs when mode == 1, before
  renderer_after_cutscene. Its `ret 4` is at 0x5ffe85 (disasm 0x5ffe80..0x5ffec0,
  measured 2026-12-17); frontier-ring.md carries its body summary.
- `FUN_004f6080` (renderer_after_cutscene) runs for each mode value. Its
  `ret 4` is at 0x4f60c9 (disasm 0x4f6080..0x4f60d0). With `DAT_007c9340`
  zero it routes to `FUN_004f5aa0` (renderer_change_resolution) with the mode;
  otherwise it stores the mode into `DAT_007c8cb8` and calls `FUN_004f63d0`
  (renderer_set_palette) with 0.
- `FUN_005ffd40` (unnamed; the graphics pass) runs only when mode == 1, with
  arguments (0, 0x800000, 0x7d000, 0). Its `ret 0x10` is at 0x5ffe2b (disasm
  0x5ffde0..0x5ffe30, measured 2026-12-17); the entry at 0x5ffd40 reads
  `[EBP+0x14]`, the first argument.

## Callers

Six call sites in three functions (XrefsTo, measured 2026-12-17):
cinematic_play `FUN_00431870` at 0x4318ec (with 1); `FUN_00435230` at
0x4352ed and 0x435314; `FUN_00482ef0` at 0x483155, 0x483195 and 0x48326f.

## Oracle

`tools/emu/renderer_mode_apply.py` runs the entry under unicorn with the
three callees hooked (`ret 0x10` shapes): the handlers record each call with
its arguments. Each case compares the trace against the model — a reset only
for mode 1, the after-cutscene call for any mode, the pass for mode 1 with
(0, 0x800000, 0x7d000, 0) — plus `DAT_007d55b8` in scratch memory, the kept
EBX/ESI/EDI sentinels, EIP and the stack pointer: the entry's `ret 4` pops
the mode word, leaving ESP at the stack top. The fixed cases are modes
(1, 0, 2, 0xFFFFFFFF) and the rest come from a seeded generator. The mutation
check plants seven model faults (`no_spritecache_reset`,
`spritecache_reset_unconditional`, `no_after_cutscene`,
`mode_arg_not_stored`, `after_cutscene_arg_wrong`, `gfx_limit_wrong`,
`gfx_called_when_mode_zero`); each is caught at the default count and at
`--count 1`.