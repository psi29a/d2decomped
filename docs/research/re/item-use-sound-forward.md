# The item use-sound call wrapper, `FUN_004c1e20`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x4c1e20 0x4c1e40`, `Disasm 0x4c17f0 0x4c18b0` and `XrefsTo
0x4c1e20` on 2026-12-22. The oracle is
`tools/emu/item_use_sound_forward.py`; it runs game.exe's own code with the call
target hooked:

```sh
cd tools/emu && .venv/bin/python item_use_sound_forward.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004c1e20` | `item_use_sound_forward` | Ten-byte wrapper: saves `ESI`, moves the `ECX` argument into `ESI`, calls the use-sound function at `0x4c17f0`, restores `ESI` and returns its answer; twelve `cc` up to 0x4c1e30 | no counterpart of the wrapper: the callers' ports do not go through 0x4c1e20 (not compared) |

## The ten bytes

```
PUSH ESI                       ; 56
MOV ESI,ECX                    ; 8b f1
CALL 0x004c17f0                ; e8 c8 f9 ff ff
POP ESI                        ; 5e
RET                            ; c3
```

The callee `0x4c17f0` is the use-sound path unit-sounds.md names ("use, via
`FUN_004c1e20`: the base's sound, then UniqueItems (quality 7) or SetItems
(quality 5) instead"); it carries no names.tsv row. Its body reads the pointer at
`[ESI+4]`, and its two exits are plain `RET`s at 0x4c1860 and 0x4c18a7, so it is
a fastcall with no stack words that answers the sound id in `EAX`. The wrapper
saves the caller's `ESI`, moves the `ECX` argument into `ESI` to fit that
convention, hands the pointer over, and gives back the answer with `ESI`
restored from the saved word. Nothing else happens here: below the entry `ESP`
the call leaves its own return word at `[entry ESP-8]` and the pushed `ESI` at
`[entry ESP-4]`, and nothing of the wrapper touches the other registers.

## Callers

XrefsTo on 2026-12-22 lists two call sites: 0x487908 in `FUN_00487740` and
0x498bdc in `FUN_00498a90`, neither carrying a names.tsv row; unit-sounds.md
calls those the item-taken-from-a-grid and from-the-belt paths. Both sites run
`MOV ECX,ESI` before the call and feed the answer back through `MOV ECX,EAX`
with `EDX` zeroed into `FUN_004b9a00`.

## The oracle

The oracle hooks the target the way `add_stat_thunk.py` hooks its targets: the
event records the `ESP` offset at target entry (`-8`: the wrapper saves `ESI`
first, then the `CALL` pushes its return word), the saved-word value readable
there, the return word `0x4c1e28`, and the seven registers as they stand; then
the model predicts the call going out with `ECX` moved to `ESI`, the callee's
answer back through the wrapper, the other registers preserved, the stack windows
holding the words the frame leaves, and a heap sentinel untouched. The fixed
cases cover distinct incoming register sets, a case with the registers set to
zero and a case with `ESI` equal to `ECX`.

`--mutation-check` plants one defect at a time in the model: the call
(`call_not_made`), what it carries or sees (`target_esp_minus_sixteen`,
`return_word_is_the_target`, `saved_esi_missing`, `saved_esi_is_zero`,
`saved_esi_is_unit`, `target_esi_is_incoming`, `target_ecx_is_zero`,
`target_eax_clobbered`), the answer (`eax_is_zero`, `eax_is_unit_argument`), the
registers and `ESP` it leaves (`esi_not_restored`, `esi_is_zero`, `ebx_is_zero`,
`edi_is_zero`, `edx_is_zero`, `ebp_is_zero_final`, `esp_off_by_four`,
`esp_off_by_eight`) and the stack words (`return_word_clobbered`,
`heap_written`). Each mutation is caught at the default count and at
`--count 1` (2026-12-22, 21 mutations).