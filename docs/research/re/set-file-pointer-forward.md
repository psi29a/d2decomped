# The SetFilePointer wrapper, `FUN_004069f0`

One-line summary: forwards `(handle in ECX, distance in EDX, two stack words)` to the
SetFilePointer import as four stack arguments and passes its answer back; `ret 8`.

Verified on game.exe 1.14d (`sha256 631066c1…adaaf`) on 2026-12-23 with
`Disasm 0x4069f0 0x406a10`, `Disasm 0x51ebd0 0x51ec20`, `Disasm 0x458180 0x4581a0` and
`XrefsTo 0x4069f0` (thirteen call sites in six caller functions). The oracle is
`tools/emu/set_file_pointer_forward.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python set_file_pointer_forward.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Behaviour | Port status |
| --- | --- | --- | --- |
| `FUN_004069f0` | `set_file_pointer_forward` | Twenty-three bytes: frame, pushes `[ebp+0xc]`, then `[ebp+8]`, then EDX and ECX, calls the import slot at `0x6cc1ac` (SetFilePointer per pefile), pops EBP, `ret 8`. That push order is the reverse of the import's argument order: the import receives ECX, EDX, `[ebp+8]`, then `[ebp+0xc]`, matching the oracle model; its answer passes through | thin Win32 wrapper (automap.md's file-I/O family) |

## Disassembly

```
004069f0  push ebp
004069f1  mov ebp,esp
004069f3  mov eax,[ebp+0xc]   ; the fourth input word
004069f6  push eax           ; forwarded last
004069f7  mov eax,[ebp+8]    ; the third input word
004069fa  push eax           ; forwarded third
004069fb  push edx           ; forwarded second (the distance)
004069fc  push ecx           ; forwarded first (the file handle)
004069fd  call [0x6cc1ac]    ; SetFilePointer (KERNEL32 import slot)
00406a03  pop ebp
00406a04  ret 8              ; its own two words are the caller's
```

Stock bytes: `55 8b ec 8b 45 0c 50 8b 45 08 50 52 51 ff 15 ac c1 6c 00 5d c2 08 00`
(read from the image on 2026-12-23). pefile maps the slot at `0x6cc1ac` to KERNEL32's
SetFilePointer, which takes four stack arguments and pops them itself.

## The wrapper family

automap.md documents this function as part of the thin Win32 wrappers the automap file
I/O runs through: `FUN_00406960` CreateFileA, `FUN_00406990` DeleteFileA,
`FUN_004069a0` CloseHandle, `FUN_004069b0` ReadFile, `FUN_004069d0` WriteFile and here
`FUN_004069f0` SetFilePointer. Its callers keep the same layout: the bnftp download path
(`bnftp_recv_file`, names.tsv) loads a handle in ECX and an offset in EDX with two
zero words pushed (`Disasm 0x51ebd0 0x51ec20`, `0x51ec01..0x51ec05`), and the automap
picker `FUN_00457f40` pushes two zero words with the handle in ECX and EDX zeroed
(`Disasm 0x458180 0x4581a0`, `0x45818d..0x458193`).

## The call sites

XrefsTo on 2026-12-23 lists thirteen sites in six functions: `FUN_0043caa0` (two),
`FUN_00458200` (five), `FUN_00457f40`, `FUN_00458750` (two), `FUN_004586e0` (two) and
`d2d_bnftp_recv_file` (`FUN_0051ebb0`, one). The five in `FUN_00458200` and the two in
each of `FUN_00458750`/`FUN_004586e0` sit in the automap save-path code automap.md
describes around `0x457f40`.

## How the oracle checks it

`tools/emu/set_file_pointer_forward.py` replaces the import stub with a recording handler
answering a fixed value, runs the adapter over the image and compares the four forwarded
words in order, ECX/EDX surviving untouched, EAX carrying the answer, the other registers
and ESP against a model transcribed from the twenty-three bytes. Fifteen mutations cover
a dropped or doubled import call, swapped words, a zeroed handle or distance, a lost
answer, an answer taken from a forwarded word, dropped or clobbered caller registers and
an off-by-one `ret`.