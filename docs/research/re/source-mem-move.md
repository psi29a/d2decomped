# SOURCE: the three-word copy forwarder `FUN_0041d2e0`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from
the disassembly of `0x41d2e0..0x41d2fb` (12 instructions, Ghidra
`Disasm` script, 2026-12-04).  The oracle is `tools/emu/storm_mem_move.py`; it
runs game.exe's own code with the one callee hooked and compares the result with
a model written from this disassembly:

```sh
cd tools/emu && .venv/bin/python storm_mem_move.py --exe /path/to/game.exe --mutation-check
```

In the image `FUN_0041d2e0` has the one caller `FUN_0041d420` (XrefsTo: 1,
`0x41d4a6`, 2026-12-04), which pushes the buffer base, `base + consumed` (from
`[record+0xc]` added to `[record+0x10]`) and the remaining count
(`0x41d49d`..`0x41d4a5`).  The name is descriptive, chosen by the agent that
traced it; game.exe has no symbol for it.  d2d has no counterpart.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041d2e0` | `storm_mem_move` | Three stack words, removed by the callee (`ret 0xc`): loads `[EBP+0x10]`, `[EBP+0xc]` and `[EBP+0x8]` into `EAX`, `ECX`, `EDX`, pushes them in that order (so `FUN_00683840` receives the three words unchanged, `EDX` = the first), `ADD ESP,0xc`, and returns the callee's `EAX`. No branch, no store of its own beyond the saved `EBP`. | no counterpart |

The callee, by what its own disassembly shows:

- `FUN_00683840` (0x711 bytes in `build/gaps/functions.tsv`, cited by address;
  no names.tsv name) is
  cdecl — the caller cleans its pushes — and returns through a plain `RET`
  (`0x6839ca`).  It reads `EDI` = the first word, `ESI` = the second and `ECX` =
  the third, forms `ECX + ESI`, and when `EDI > ESI` and `EDI < ECX + ESI`
  (`0x683854`, `0x68385a`) jumps to `0x683a04`, which copies backwards with
  `STD` / `MOVSD.REP`.  The sibling `FUN_0041d2a0` (`storm_mem_copy`,
  names.tsv) forwards its three words to `FUN_006829c0` instead.

## The disassembly

```text
0041d2e0  PUSH EBP                       ; PUSH
0041d2e1  MOV EBP,ESP                    ; MOV
0041d2e3  MOV EAX,dword ptr [EBP + 0x10] ; MOV
0041d2e6  MOV ECX,dword ptr [EBP + 0xc]  ; MOV
0041d2e9  MOV EDX,dword ptr [EBP + 0x8]  ; MOV
0041d2ec  PUSH EAX                       ; PUSH
0041d2ed  PUSH ECX                       ; PUSH
0041d2ee  PUSH EDX                       ; PUSH
0041d2ef  CALL 0x00683840                ; CALL
0041d2f4  ADD ESP,0xc                    ; ADD
0041d2f7  POP EBP                        ; POP
0041d2f8  RET 0xc                        ; RET
```

## The oracle

`tools/emu/storm_mem_move.py` hooks `0x683840` with no stack popped and answers
a fresh random value per case; that value is what the function returns.  The
function has no branch, so the cases enumerate the dword extremes (0, 1,
0x7fffffff, 0x80000000, 0xffffffff) for each of the three words and one mark per
position before the random ones.  A case checks the hook event (the three words
plus `EDX`, `ECX`, `EAX` and `EBP` as the callee receives them), the returned
`EAX`, `EIP == RET_MAGIC`, the `ESP` the `RET 0xc` leaves (the entry `ESP + 0x10`:
the `ret` and the three words it pops), the restored `EBP`, `ESI`, `EDI` and
`EBX`, the saved-`EBP` slot at `[entry ESP - 4]` and the three caller words.
`--mutation-check` plants defects, one `caught` line each (four word orders or zeroed words, two
register claims, a second call like the sibling's, three returned values, three
`ESP` claims, three clobbered registers, a written `[entry ESP - 4]` and a
written caller word) and requires each of them caught.
