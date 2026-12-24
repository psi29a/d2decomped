# The equipment_check call wrapper, `FUN_004c1c10`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x4c1c10 0x4c1c30`, `Disasm 0x4c1860 0x4c18b0` and `XrefsTo
0x4c1c10` on 2026-12-22. The oracle is
`tools/emu/equipment_check_forward.py`; it runs game.exe's own code with the
call target hooked:

```sh
cd tools/emu && .venv/bin/python equipment_check_forward.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004c1c10` | `equipment_check_forward` | Ten-byte wrapper: saves `EBX`, moves the `ECX` argument into `EBX`, calls equipment_check (`0x4c1350`), restores `EBX` and returns its answer; ten `cc` up to 0x4c1c20 | no counterpart of the wrapper: the callers' ports call equipment_check's port directly (not compared) |

## The ten bytes

```
PUSH EBX                       ; 53
MOV EBX,ECX                    ; 8b d9
CALL 0x004c1350                ; e8 38 f7 ff ff
POP EBX                        ; 5b
RET                            ; c3
```

`0x4c1350` is equipment_check, per its names.tsv row: a fastcall that takes its
unit in `EBX`, no stack words, and answers in `EAX` (its epilogue at 0x4c18a4
is `MOV EAX,EDI; POP EDI; RET`). The wrapper moves the caller's `ECX` argument
into `EBX` to fit that convention, saves the caller's `EBX` on the stack across
the call, and gives back the answer with `EBX` restored from the saved word.
Nothing else happens here: below the entry `ESP` the call leaves its own return
word at `[entry ESP-8]` and the pushed `EBX` at `[entry ESP-4]`, and nothing of
the wrapper touches the other registers.

## Callers

XrefsTo on 2026-12-22 lists two call sites: 0x4b11de in `FUN_004b1090` and
0x45d509 in `FUN_0045d4b0`, neither of them carrying a names.tsv row. The site
at 0x45d509 runs right after `MOV ECX,ESI; CALL 0x45d3e0`, passing the pointer
held in ESI to both calls. Other research notes mention the function as a panel
refresh call on stat-change paths (net-packets.md), where that reading is not
tied to this address's own bytes.

## The oracle

The oracle hooks equipment_check the way `add_stat_thunk.py` hooks its targets:
the event records the `ESP` offset at target entry (`-8`: the wrapper's frame
saves `EBX` first, then the `CALL` pushes its return word), the saved-word value
readable there, the return word `0x4c1c18`, and the seven registers as they
stand; then the model predicts the call going out with `ECX` moved to `EBX`, the
callee's answer back through the wrapper, the other registers preserved, the
stack windows holding the words the frame leaves, and a heap sentinel untouched.
The fixed cases cover distinct incoming register sets, a case with the registers
set to zero and a case with `EBX` equal to `ECX`.

`--mutation-check` plants one defect at a time in the model: the call
(`call_not_made`), what it carries or sees (`target_esp_minus_sixteen`,
`return_word_is_the_target`, `saved_ebx_missing`, `saved_ebx_is_zero`,
`saved_ebx_is_unit`, `target_ebx_is_incoming`, `target_ecx_is_zero`,
`target_eax_clobbered`), the answer (`eax_is_zero`, `eax_is_unit_argument`), the
registers and `ESP` it leaves (`ebx_not_restored`, `ebx_is_zero`,
`esi_not_kept`, `edi_is_zero`, `edx_is_zero`, `ebp_is_zero_final`,
`esp_off_by_four`, `esp_off_by_eight`) and the stack words
(`return_word_clobbered`, `heap_written`). Each mutation is caught at the
default count and at `--count 1` (2026-12-22, 21 mutations).