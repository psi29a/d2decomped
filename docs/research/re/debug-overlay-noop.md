# One-byte RET stub called from the FPS/debug overlay `FUN_00481850`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the disassembly of
`0x481850..0x481851` with `objdump -d`, 2026-12-09. The function is one byte long:

```text
00481850 RET                  ; the whole body; int3 padding follows at 0x481851
```

No instruction sits between it and the `int3` padding that ends the region, and Ghidra's decompilation
of `FUN_00481850` is an empty function with a bare `return`. It reads no global, writes nothing and
takes no argument.

```sh
cd tools/emu
.venv/bin/python debug_overlay_noop.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00481850` | `debug_overlay_noop` | One byte, `C3`: a RET with no operand and no body. No arguments are consumed, no global is read or written and EAX keeps whatever the caller left in it. Caller `FUN_00477980` (the FPS/debug overlay) at `0x477bac`; 1 site measured 2026-12-09 | not ported; nothing to port |

## The caller

`grep -n "call.*0x481850"` over an `objdump -d` dump of the binary (one pass, 2026-12-09) lists one
call site, `0x477bac`. It lies inside `FUN_00477980`, which net-join.md and frontier-ring.md name as the
FPS/debug overlay: the function formats FPS, ping, video mode and the GFX/sprite-cache/cel-data memory
lines through `d2d_renderer_debug_text`. The stub is reached inside the branch guarded by
`DAT_007bb3ac == 0`, in the sequence

```text
FUN_005fee70 -> FUN_005fee60      ; the cel-data cache numbers printed above
debug text "CelData Cache Memory->%i of %i"
call FUN_00481850                 ; 0x477bac: this stub, doing nothing
call FUN_00477760
```

So a live debug path calls it and gets nothing back. Nothing in the surrounding code branches on a
result from it either; the caller discards whatever EAX holds.

## Oracle

`tools/emu/debug_overlay_noop.py` checks what "does nothing" has to mean for a stub like this, since
there is no computation to compare against:

- EIP lands on the harness return marker, so the body really ends at the RET;
- ESP comes back at `entry + 4`, the value a plain RET leaves after popping its own return address.
  This is what separates `ret` from a hypothetical `ret n`: consuming stack arguments would move it up;
- EAX still holds the zero the harness writes on entry, so no hidden return value exists;
- a 32-byte watched buffer is intact, so nothing is written anywhere near the call.

Cases pass decoy pointers, including unmapped ones such as `0xDEADBEEF`, and any fault is reported as a
case failure rather than letting the emulator abort the run: since the stub reads nothing, an argument
that points nowhere must not change the outcome. That closes the last way this function could hide
work, one that would sit behind the single RET byte if it were misread.

Four wrong claims are planted — the stub pops one stack argument (`ret 4`), consumes two (`ret 8`),
returns a nonzero value in EAX, and writes a byte into the watched buffer — each caught on the default
run as well as at `--count 1`.