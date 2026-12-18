# FUN_00512ed0 — `screen_clear_blit`

Traced 2026-12-18 with tools/emu/screen_clear_blit.py. 177 bytes,
`0x512ed0..0x512f81`, plain `RET`: the busy-clear path returns at 0x512f48..4c
and the remaining paths through the epilogue at 0x512f7c..81, both as `POP ESI`
/ `MOV ESP,EBP` / `POP EBP` / `RET`, so the frame unwinds the stack and a
callee's argument popping stays invisible to the caller. ECX is the partial-
clear flag (saved into ESI at 0x512edf). XrefsTo (measured 2026-12-18) gives
two calls — `FUN_00511720` at 0x511767 with ECX = 1 (the DirectDraw slot
`+0x18` begin-frame entry, gdi-driver.md and video-drivers.md) and
`direct3d_release` (`FUN_00511a80`) at 0x511a92 with ECX = 0, inside the
release rounds its own row documents (frontier-ring.md) — plus a data
reference: 0x512ed0 sits at 0x72f794, the `+0xc4` "Clear the buffer" entry of
the DirectDraw driver table based at 0x72f6d0 (video-drivers.md's "SW
(DirectDraw entry)" column).

## Disassembly (0x512ed0..0x512f81)

| Address | Instruction | Meaning |
| --- | --- | --- |
| 00512ed0..ee | `PUSH EBP` / `MOV EBP,ESP` / `SUB ESP,0x64` / `PUSH ESI` | frame; the incoming ECX is kept in ESI |
| 00512ed7..ef | `PUSH 0x60` / `LEA EAX,[EBP-0x60]` / `PUSH 0` / `PUSH EAX` / `MOV dword [EBP-0x64],0x64` / `CALL 0x681ef0` / `ADD ESP,0xc` | `_memset(EBP-0x60, 0, 0x60)` over a local whose first word holds 0x64: a self-describing struct of one size word plus 0x60 payload bytes |
| 00512eed..fe | `MOV EAX,[0x881280]` / `TEST EAX,EAX` / `MOV dword [EBP-0x14],0` / `JZ 0x512f7c` | the draw-surface interface pointer (the global ddraw-surfaces-open.md and direct3d_release.py document); null jumps straight to the epilogue, clearing nothing; a zero is also stored at `[EBP-0x14]`, one word inside the payload |
| 00512f00..15 | `MOV ECX,[EAX]` / `LEA EDX,[EBP-0x64]` / five `PUSH`es (`EDX`, `0x400`, `0`, `0`, `0`) / `PUSH EAX` / `MOV EAX,[ECX+0x14]` / `CALL EAX` | calls virtual slot `+0x14` of `[[obj]]` through six stack words `(obj, 0, 0, 0, 0x400, &struct)`; the answer code comes back in EAX |
| 00512f17..20 | `TEST EAX,EAX` / `JZ 0x512f7c` / `CMP EAX,0x887601ae` / `JNZ 0x512f70` | 0: done, the buffer is untouched. `DDERR_SURFACEBUSY`: the manual-clear path below. Any other code: the error logger |
| 00512f22..4c | `TEST ESI,ESI` / `JZ 0x512f4d` / `MOV ECX,[0x7c913c]` / `MOV EDX,[0x7c9154]` / `ADD ECX,-0x2f` / `IMUL ECX,[0x7c9138]` / three `PUSH`es / `CALL 0x681ef0` / `ADD ESP,0xc` | flag non-zero: `_memset(base, 0, (height-0x2f)*width)` — the reduced split gdi-driver.md describes for the GDI side's persistent clear |
| 00512f4d..6f | `MOV EAX,[0x7c913c]` / `IMUL EAX,[0x7c9138]` / `MOV ECX,[0x7c9154]` / three `PUSH`es / `CALL 0x681ef0` | flag zero: `_memset(base, 0, height*width)` — the whole draw buffer |
| 00512f70..77 | `MOV EDX,EAX` / `MOV ECX,0x6de1f0` / `CALL 0x5103b0` | `ddraw_error_log` (src-frontier.md) with the string at 0x6de1f0, "Blit (screen clear) failed!", and the code; the buffer is left alone |
| 00512f7c..81 | `POP ESI` / `MOV ESP,EBP` / `POP EBP` / `RET` | the epilogue the paths that clear nothing share; the cleared-busy case returns at 0x512f48..4c with the same four instructions |

## Reading

The three globals are the draw-buffer width / height / base that gdi-driver.md
and ddraw-surfaces-open.md document (0x7c9138 / 0x7c913c / 0x7c9154). The
blit itself is delegated to the surface interface at DAT_0x881280: slot `+0x14`
receives the self-describing struct (size word 0x64 then 0x60 bytes), four
constant words and the object pointer, and answers an HRESULT. Only
`DDERR_SURFACEBUSY` (0x887601ae) makes this function clear by hand — the
drawn frame is lost either way, but a busy surface keeps its pixels until the
function zeroes them itself; the flag word decides whether the bottom 0x2f rows
(the panel strip the tile view box leaves out, automap.md) survive.

The `_memset` at 0x681ef0 branches on DAT_0x994c88: zero takes the scalar
`STOSD.REP` path, non-zero jumps to `__VEC_memzero` at 0x68a797 (both verified
by disassembly; the emulator oracle forces 0 and gives the instruction budget
room for one count per cleared word).

## Oracle

The rig builds a fake interface object whose vtable slot `+0x14` points at a
recording hook that captures the six call words, the struct's size word and
whether its 0x60 payload bytes are still zero (the frame below the entry ESP is
poisoned with 0xE8 first, so an uncleared payload shows as poison), plus a hook
on `ddraw_error_log` recording its context pointer and code; DAT_0x994c88 is
forced to 0. The model replays the answer paths from the case spec and compares
the recorded events, the draw-buffer words against the predicted cleared/untouched
split, ESP after return and the kept ESI. Five fixed cases cover busy with a
non-null argument, busy with a null one, a null interface, an answer of 0 and
an unrelated code; random cases re-roll those three inputs. The planted defects
— `reduced_off_by_one`, `size_paths_swapped`, `no_clear_on_busy`,
`struct_header_zero`, `payload_not_cleared`, `clear_when_obj_null`,
`clears_also_on_error_hr`, `error_log_context_wrong` and `no_error_log` —
diverge from the baseline model on a fixed case (the module's self-check proves
it) and are caught at the default count and at `--count 1` (2026-12-18).

```
cd tools/emu && .venv/bin/python screen_clear_blit.py --exe /path/to/game.exe --mutation-check
```
