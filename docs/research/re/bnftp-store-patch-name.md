# BNFTP: storing the patch name — game.exe 1.14d

One row of `build/gaps/functions.tsv` read from the local disassembly of game.exe
1.14d (SHA-256 `631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`):
`Disasm` over the function's own range, `DumpBytes 0x51e370 0x51e3b0 0x20` for its
bytes and `XrefsTo 0x51e370` for its callers (`grep -nE '^0051e3' build/gaps/functions.tsv`
lists the row). [bnclient.md](bnclient.md) "BnDownload.cpp: BNFTP and patching"
names the three globals this entry touches: `0x881c50` is the percent shown, and
the critical section `0x881f64` guards the patch name at `0x881d60`. The oracle
is [tools/emu/bnftp_store_patch_name.py](../../../tools/emu/bnftp_store_patch_name.py).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0051e370` | `bnftp_store_patch_name` | No stack word, bare `RET`, answering 1. `ECX` is the text and `EDX` its length. `PUSH ESI` / `PUSH EDI` save the incoming pair — the registers the epilogue pops — and `PUSH 0x881f64` hands the section to the import at `0x6cc218`, `EnterCriticalSection`. `MOV ESI,EDX` / `MOV EDI,ECX` then move the arguments into the registers the copy is pushed through, and the three pushes give `FUN_0041d2a0`, `storm_mem_copy`, its `ret 0xc` frame: `memcpy(0x881d60, ECX, EDX)`. The section is pushed a second time, `MOV dword ptr [0x00881c50],0x0` resets the download percent, and the import at `0x6cc214`, `LeaveCriticalSection`, releases it. `XrefsTo 0x51e370` on 2026-12-10 lists `FUN_0051a9c0` at `0x51aaf4`, `FUN_00520e50` at `0x520e9b` and `FUN_005212d0` at `0x5213eb`. | not compared |

## `FUN_0051e370` (`bnftp_store_patch_name`)

58 bytes, `565768641f88008bf28bf9ff1518c26c00565768601d8800e813efefff68641f8800 c705501c880000000000ff1514c26c005fb8010000005ec3`
(`DumpBytes 0x51e370 0x51e3b0 0x20`; the `cc` bytes past the `RET` are padding):

```
0051e370  PUSH ESI                        ; 56          the incoming ESI, saved
0051e371  PUSH EDI                        ; 57          the incoming EDI, saved
0051e372  PUSH 0x881f64                   ; 68 64 1f 88 00
0051e377  MOV ESI,EDX                     ; 8b f2       the length
0051e379  MOV EDI,ECX                     ; 8b f9       the text
0051e37b  CALL dword ptr [0x006cc218]     ; ff 15 18 c2 6c 00   EnterCriticalSection
0051e381  PUSH ESI                        ; 56          third argument, the length
0051e382  PUSH EDI                        ; 57          second argument, the text
0051e383  PUSH 0x881d60                   ; 68 60 1d 88 00      first, the patch name
0051e388  CALL 0x0041d2a0                 ; e8 13 ef ef ff      storm_mem_copy
0051e38d  PUSH 0x881f64                   ; 68 64 1f 88 00
0051e392  MOV dword ptr [0x00881c50],0x0  ; c7 05 50 1c 88 00 00 00 00 00
0051e39c  CALL dword ptr [0x006cc214]     ; ff 15 14 c2 6c 00   LeaveCriticalSection
0051e3a2  POP EDI                         ; 5f
0051e3a3  MOV EAX,0x1                     ; b8 01 00 00 00
0051e3a8  POP ESI                         ; 5e
0051e3a9  RET                             ; c3
```

The frame balances without an `EBP`: the two saved registers sit at `ENTRY_ESP
- 0x4` and `- 0x8`, and the three calls consume five words between them, one for
each critical-section import and three for the copy. After `EnterCriticalSection`
pops its one argument `ESP` is back at the saved `EDI` slot, so the second group
of three pushes reuses the words the first group freed. The leave's own section
word lands over the copy's length word and its return address over the copy's
source word, which is why the frame below the entry `ESP` ends up holding the
section, the leave's return address, the patch-name constant and the copy's return
address at `- 0xc`, `- 0x10`, `- 0x14` and `- 0x18`.

`FUN_0041d2a0` reads `[EBP + 0x10]`, `[EBP + 0xc]` and `[EBP + 0x8]` into `EAX`,
`ECX` and `EDX`, pushes them back in that order and calls `0x006829c0`, so the
argument order is the patch name, the text and the length.

`ECX` and `EDX` are not claimed by the oracle: the two imports are replaced by
handlers that cannot show what the real ones leave in them. `tools/emu/bnftp_store_patch_name.py`
checks its fixed and random cases, and `--mutation-check` plants its defects,
one at a time, requiring each to be caught; `cd tools/emu && .venv/bin/python
bnftp_store_patch_name.py --exe /path/to/game.exe --mutation-check` prints the
case and caught-mutation totals (run 2026-12-15).