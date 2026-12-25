# The superior attempt, `FUN_005C2AD0`

One-line summary: forwards the object through a dropped data read, then runs the superior
attempt on the record and hands its flag back through EAX.

Verified on game.exe 1.14d (`sha256 631066c1…adaaf`) on 2026-12-23 with
`Disasm 0x5c2ad0 0x5c2b30`, `Disasm 0x5c2970 0x5c2abf` and `XrefsTo 0x5c2ad0` (two call
sites). The oracle is `tools/emu/item_make_superior.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python item_make_superior.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Behaviour | Port status |
| --- | --- | --- | --- |
| `FUN_005C2AD0` | `item_make_superior` | Twenty-three bytes: saves ESI/EDI, forwards ECX (obj) as a stack word to `item_data_30` and drops its answer, pushes EDX (rec), thiscalls `FUN_005C2970(obj, rec)` and returns its flag; plain `RET` with the companion registers restored | no counterpart (drops.md's rare-roll superior remake) |

## Disassembly

```
005c2ad0  push esi                 ; save the companion registers
005c2ad1  push edi
005c2ad2  mov  esi,ecx             ; obj: the argument
005c2ad4  push esi                 ; forward it to the data read as a stack word
005c2ad5  mov  edi,edx             ; rec: the second argument
005c2ad7  call 0x62a670            ; item_data_30 (names.tsv): its answer is dropped
005c2adc  push edi                 ; forward rec as thiscall's stack word
005c2add  mov  ecx,esi             ; the object again
005c2adf  call 0x5c2970            ; the superior attempt; returns the success flag
005c2ae4  pop  edi                 ; and with them: plain RET
005c2ae5  pop  esi
005c2ae6  ret
```

Stock bytes: `56 57 8b f1 56 8b fa e8 94 7b 06 00 57 8b ce e8 8c fe ff ff 5f 5e c3`
(read from the image on 2026-12-23). Both callees clean their single stack word
themselves (item_data_30 ends `RET 4` past its null assert, `Disasm 0x62a670 0x62a6b8`;
`FUN_005C2970` ends `RET 0x4`, same window), so the frame balances around the two calls.

## Call sites and the documented role

XrefsTo (2026-12-23) lists `0x557374` tail-jumped from inside the `FUN_00557320` region
and `0x5575e9` called from `FUN_00557450`. Both sites load ECX from a dereferenced pointer
and EDX from a record, then test the answer: non-zero takes this path, zero falls through
to `FUN_005572a0`. drops.md documents the pair on the rare roll's fallback: "remakes it
superior (`FUN_005c2ad0`) and normal when that fails (`FUN_005572a0`)" — which fixes the
reading of EAX as a success flag.

## The oracle

The oracle hooks both callees with their one stack word each: the data read answers a fixed
junk value (its result is dropped) and the attempt answers per case, from the flag values
through to a wide negative-looking word. Fixed cases pair those answers with distinct obj
and rec pointers; random cases follow. Sixteen planted model bugs are caught at the default
count and at `--count 1`: a skipped, doubled or reordered data read, rec dropped or swapped
into the getter's word, the flag lost, cut to its low byte or replaced by the dropped
read's answer, ESI/EDI left down or coming back as rec, companion registers cleared, ECX
or EDX zeroed at exit and ESP one word short or long.