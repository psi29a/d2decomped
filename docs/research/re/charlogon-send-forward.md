# The CHARLOGON sender adapter, `FUN_00449e10`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x449e10 0x449e30`, `Disasm 0x44a380 0x44a3b0`,
`Disasm 0x434ba8 0x434bc0`, `Disasm 0x441b38 0x441b50` and `XrefsTo 0x449e10` on
2026-12-22. The oracle is `tools/emu/charlogon_send_forward.py`; it runs
game.exe's own code with the call target hooked:

```sh
cd tools/emu && .venv/bin/python charlogon_send_forward.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00449e10` | `charlogon_send_forward` | Fifteen bytes: saves EBP as a frame pointer, moves the one stdcall stack word into ECX, calls the CHARLOGON sender at `0x44a380`, restores EBP and returns its answer; `RET 4`; one `cc` up to 0x449e20 | no realm client in d2d (mcp-connect.md), so nothing is compared |

## The fifteen bytes

```
PUSH EBP                       ; 55
MOV EBP,ESP                    ; 8b ec
MOV ECX,dword ptr [EBP + 0x8]  ; 8b 4d 08
CALL 0x0044a380                ; e8 65 05 00 00
POP EBP                        ; 5d
RET 4                          ; c2 04 00
```

then one `cc`. mcp-connect.md:143 already reads it as "(a; ret 4): FUN_0044a380
(ECX a), the 0x07 CHARLOGON sender". The callee builds its packet from a
0x400-byte frame of its own (Disasm on 2026-12-22) and takes its argument in
ECX; this wrapper saves EBP as the frame pointer, moves the one stdcall stack
word into ECX, hands it over and gives back whatever the sender answers in EAX
after `POP EBP` and `RET 4`, which pops both of this function's words. Nothing
of the wrapper touches the other registers, and nothing rewrites the caller's
return word or the argument word above its entry `ESP`.

## Callers

XrefsTo on 2026-12-22 lists two sites, both pushing a record's +0xbd field:
0x434bb9 in `frontend_char_enter` (`FUN_00434a00`, names.tsv; the name string at
DAT_007795d4+0xbd per its row) and 0x441b46 in `FUN_00441a90` (the +0xbd field of
the record at [0x77bbd8], followed by a push of 0x43dbf0, one of the loop steps
mcp-connect.md names). Neither caller address carries a names.tsv row.

## The oracle

The oracle hooks the sender the way `add_stat_thunk.py` hooks its targets: the
event records the `ESP` offset at target entry (`-8`: the frame saves EBP first,
then the `CALL` pushes its return word), the saved EBP word, the caller's return
word and the argument word read from below the target's `ESP`, and the seven
registers as they stand — EBP being the frame pointer there, not its incoming
value. Then the model predicts the adapter moving the stack word to ECX, the
sender's answer back through `POP EBP` and `RET 4`, the other registers
preserved, the stack windows holding the words the frame leaves, and a heap
sentinel untouched. The fixed cases put the argument on 0, 1, the unsigned max,
2 and the sign edge among other values with distinct incoming registers, so the
moved argument, the saved frame pointer and the restored one each differ; random
cases add colliding values.

`--mutation-check` plants one defect at a time in the model: the call
(`call_not_made`), what it carries or sees (`target_esp_off_by_four`,
`return_word_is_the_target`, `saved_ebp_missing`, `saved_ebp_is_zero`,
`saved_ebp_is_argument`, `target_ebp_not_frame_pointer`, `target_ecx_is_zero`,
`target_ecx_is_incoming`, `target_eax_clobbered`), the words
(`argument_word_clobbered`), the answer (`eax_is_zero`, `eax_is_argument`), the
registers and `ESP` it leaves (`esi_not_kept`, `edi_is_zero`, `edx_is_zero`,
`ebx_is_zero`, `ebp_is_zero_final`, `esp_off_by_four`, `esp_off_by_eight`) and
the heap sentinel (`heap_written`). Each mutation is caught at the default count
and at `--count 1` (2026-12-22, 21 mutations).