# The primary archive open wrapper `FUN_00517332`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), traced
2026-12-14. `mpq-archives.md` opens the primary archives through this
function and left its signature as an open thread; `archive-open-drive-retry.md`
covers the fallback it reaches through `FUN_00517299`. This is the wrapper.

The oracle is `tools/emu/archive_open_with_retry.py`; it runs game.exe's own
code against scripted answers from the debug allocator, `FUN_00517299`, the
caller-supplied callback and `Sleep`:

```sh
cd tools/emu && .venv/bin/python archive_open_with_retry.py --exe /path/to/game.exe --mutation-check
```

## The reading

122 bytes, `0x517332..0x5173ab`, fastcall ECX and EDX plus two stack words,
`RET 0x8`. No stack cookie.

```text
00517342  EDI = 0x6debb8                     ; ".\SRC\Archive.cpp"
00517347  alloc(0x20a, 0) with ECX 0x108     ; the debug allocator's two stack dwords + ECX/EDX
0051735a  [record+0] = 0                     ; the handle word starts at zero
0051735b  EBX = record+4                     ; the sub-object the open gets in EAX
00517360  loop: FUN_00517299(ECX, stack2, EDX) ; pushed that way, self-cleaning (ret 0xc)
00517372  [record+0] = answer                ; the handle word
00517374  JNZ -> return record               ; success hands back the block
00517376  CMP stack1, 0 / JZ -> fail         ; no callback address: straight to the failure path
0051737b  CALL [stack1]                      ; the caller's retry callback, no arguments set up
00517380  TEST EAX,EAX / JZ -> fail          ; a zero answer ends it too
00517382  Sleep(100)                         ; through the IAT at 0x6cc258 (stdcall)
0051738a  CMP [record+0], 0 / JZ -> loop     ; still zero: try the open again
00517398  fail: free(0x21a, 0) with record and the tag; return 0
```

So `InitPrimaryMpqs` (mpq-archives.md) gets a wrapper that allocates the
0x20a-byte tracking block, asks `FUN_00517299` for the open, and on failure can
run a caller-supplied callback before sleeping 100 ms and retrying; the first
stack word is both compared with zero and used as the callback address, which
is why passing 0 there means "no retry". The failure path frees the block with
the tag `0x21a` and returns 0, while success returns the block with the handle
at +0.

The two words `FUN_00517332` forwards to `FUN_00517299` (its saved ECX and EDX)
carry what its callers pass on — in `InitPrimaryMpqs`, an archive name pointer
and a priority — and the second stack word is forwarded as it stands.

## What belongs to it

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00517332` | `archive_open_with_retry` | As above, verified by the oracle. Checked directly by tools/emu/archive_open_with_retry.py --mutation-check | `game::open_game_data` opens its archives through the port's Storm adapter; this wrapper's callback retry has no counterpart there |