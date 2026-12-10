# FUN_005aa1c0 — `record_unique_mods_apply`

A callback with no direct caller; its xref is the table slot at 0x73c858. It takes ECX
a unit, EDX a holder and one unread stack slot (`ret 4`). The answer is the constant 1 along each
path - the interesting part is which calls happen.

## The disassembly (0x5aa1c0..0x5aa23e)

| Address  | Instruction                                        | Role                                          |
|----------|----------------------------------------------------|-----------------------------------------------|
| 0x5aa1c3 | `mov edi,edx; test; jz`                             | null holder bails                              |
| 0x5aa1cb | `[edi+4]` handle, sign and +0xb6c limit checks      | inlined row lookup of the control block        |
| 0x5aa1f0 | `[esi+0x4c]` against the +0xa80 limit               | the record's own bound test                    |
| 0x5aa204 | `mov ecx,1` / range tests on `[esi+0x50]`          | clamp: [0, 0xf] passes, anything else is 1     |
| 0x5aa215 | `call FUN_0045ae20` (ECX holder)                    | first read result pushed                       |
| 0x5aa21d | `call FUN_0045adf0` (ECX holder)                    | second read result pushed                      |
| 0x5aa228 | `call FUN_00620bb0`                                 | unit_room on the holder, cdecl ret 4           |
| 0x5aa231 | `call FUN_0054e600` (ECX unit, EDX room)            | the mods application, fastcall ret 0x10        |

The five pushed dwords balance exactly: unit_room consumes EDI, and FUN_0054e600 -
the unique/superunique mods routine verified against gamedata.cpp:374 and objgroups.cpp
- takes the row's +0x4c value plus the two read results and finally the clamp as its
four stack parameters. The handle lookup reads the control block globals directly
(0x744304, row base +0xb64, limit +0xb6c), so it does not go through FUN_0064b0c0;
the row-null bail at 0x5aa1ee cannot trigger with a non-zero row base.

## The oracle

`tools/emu/record_unique_mods_apply.py` installs a synthetic control block (limit 8,
+0xa80 bound 0x100) so the inlined lookup resolves rows it filled itself, hooks the
four callees with synthetic answers and checks each tuple plus the returned dword.
Mutants `handle_limit_gate_ignored`, `handle_sign_gate_ignored`,
`rec_code_gate_ignored`, `clamp_range_high_open`, `clamp_default_zero` and
`mods_args_swapped` are each caught at the default count and at `--count 1`. The
clamp's low edge is [0, 0xf]: a zero +0x50 field passes through as 0, unlike an
out-of-range one which becomes 1.