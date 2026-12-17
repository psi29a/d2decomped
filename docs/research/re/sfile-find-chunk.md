# SOURCE: the SFile chunk search — game.exe 1.14d

One function traced here, `build/gaps/functions.tsv` row `0041b210`, the
chunk-header walk of SOURCE/SFILE.CPP. Read from the disassembly (112 bytes,
a plain `RET`) and its two callees (`sfile_read5` at `FUN_0041b050` and
SFileSetFilePointer at `FUN_004165a0`, both stdcall); run by
`tools/emu/sfile_find_chunk.py` (`--mutation-check`), which hooks both
callees, feeds scripted 8-byte headers into the read buffer, answers the
seek calls from a scripted list of positions and reads the two-dword output
block back after the run. Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x41b210 0x41b280`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041b210` | `sfile_find_chunk` | ESI the handle, EBX the 4cc to look for, EDI a two-dword output. Each step reads 8 bytes with `sfile_read5(handle, buf, 8, 0, 0)`; a 0 answer ends the walk with 0. When the header's first dword equals EBX, the size word goes to `[EDI]`, then SFileSetFilePointer(handle, 0, 0, 1) gives the position just past the header: that value goes to `[EDI+4]` and the answer is 1 when it is not -1. Otherwise the size word is skipped with SFileSetFilePointer(handle, size, 0, 1); a -1 answer ends the walk with 0, and so does a 0 answer on the next read. Two call sites (XrefsTo, measured 2026-12-17), both in `FUN_0041b280` (`sfile_open_wave_stream`, sfile-open-wave-stream.md): 0x41b417 looks for `'fmt '` and 0x41b49d for `'data'` | not compared with d2d yet |

## What the oracle pins

Run `cd tools/emu && .venv/bin/python sfile_find_chunk.py --exe /path/to/game.exe --mutation-check` (2026-12-17): twenty-one planted model defects, each caught — the read's byte count or its
extra zero word, the 4cc test inverted or applied to the first header only,
the skip's offset zeroed or its method or high word wrong, the skip failure
ignored, the hit's seek offset, method or high word wrong, the size word, the
position word or both left unwritten in the output block, the answer
inverted, forced to 1 or 1 on the stream end, EBX, ESI, EDI taken as
clobbered and EBP left unrestored. Fixed cases cover an immediate hit, a
stream with no header, one miss then a hit, a failing skip, a stream end
after a skip, a hit whose position call answers -1, two misses then a hit and
a zero 4cc with a zero size; random padding runs to `--count`.

The two `PUSH 0x1` / `PUSH 0x0` words at the loop head (0x41b233, 0x41b235)
belong to the SFileSetFilePointer call of the branch below them: they are the
high and method words, method 1 (current position) on both paths, and the
callee pops them with its `RET 0x10`.