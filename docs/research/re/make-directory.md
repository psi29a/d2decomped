# SOURCE: make directory — game.exe 1.14d

Row `00406a10` (255 bytes) of `build/gaps/functions.tsv` carried status
`cited` on 2026-12-18 (`python3 tools/gaps.py`): the module and file columns
empty, nine callers, three callees, two ported callers. The cites are
automap.md:294 (the save path's `<save>\<sub>\` trial, "made with
`FUN_00406a10`"), runtime-support.md:238 (the folder `FUN_00406c40` builds
from `SHGetFolderPathA`, "the folders made by `FUN_00406a10`") and
tools/emu/automap_index.py:14, :73 and :108 (the automap oracle hooks the
function among the file calls, its `_mkdir` handler logging the path in
ECX); queue item BK753 lists /Main.cpp. The oracle is
`tools/emu/make_directory.py`. Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x406a10 0x406b15 /tmp/d.txt

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00406a10` | `make_directory` | 255 bytes per the gaps row, ECX a path, `RET 0`, the answer in EAX. A null or empty path answers 0. For each backslash `FUN_00413490` (str_find_char) finds from index 1 on, the text before it is cut into the 0x104-byte frame buffer through `FUN_006829c0` (memmove), NUL-terminated, and handed to CreateDirectoryA (the import at 0x6cc1b8) with a null security word. A success advances to the next hit from hit + 1; a failure whose GetLastError (0x6cc1b4) is 0xb7 or 5 re-checks GetFileAttributesA (0x6cc1b0) under the TEST AL,0x10 at 0x406ab7, which the 0xFFFFFFFF of a missing name passes, so only a name that exists as a file answers 0; any other create error answers 0 at once; a separator at offset 0x104 or beyond answers 0 before any create; a path that runs out of separators answers 1. `XrefsTo 0x406a10` on 2026-12-18 lists 11 call sites in nine functions. `tools/emu/make_directory.py` runs it | no counterpart |

The **d2d** column is as in [game-frontier.md](game-frontier.md). The name
follows automap_index.py:14, which lists "00406a10 make directory" among
the file calls of the automap picker and hooks it at :73 as its `_mkdir`.
The body makes each directory prefix of the path: the text before a
separator is a prefix, the separators themselves are not part of any
prefix, and the text after the last separator is not made.

## `FUN_00406a10` (`make_directory`)

255 bytes per the gaps row, the disassembly running in two ranges,
`0x406a10..0x406a59` and `0x406a60..0x406b14`, with the 6-byte padding at
`0x406a5a..0x406a5f` excluded from the size. Head bytes `55 8b ec 81 ec 0c 01 00 00 a1 e0 9d 74 00 33 c5 89 45 fc 53 8b
d9 85 db c7 85 f4 fe ff ff 01 00 00 00` (read from the PE image at the file
offset of `0x406a10`, 2026-12-18):

```
00406a10  PUSH EBP / MOV EBP,ESP / SUB ESP,0x10c / MOV EAX,[0x749de0]
00406a1e  XOR EAX,EBP / MOV [EBP-4],EAX / PUSH EBX / MOV EBX,ECX / TEST EBX,EBX
00406a28  MOV [EBP-0x10c],1 / JZ 0x406b04                  ; null path -> 0
00406a38  CMP byte [EBX],0 / JZ 0x406b04                   ; empty path -> 0
00406a41  PUSH EDI / PUSH 0x5c / LEA EAX,[EBX+1] / PUSH EAX
00406a48  CALL 0x413490 / MOV EDI,EAX / TEST EDI,EDI / JZ 0x406aee  ; no separator -> 1
00406a57  PUSH ESI / JMP 0x406a60
00406a60  MOV ESI,EDI / SUB ESI,EBX / CMP ESI,0x104 / JNC 0x406ae3  ; offset >= 0x104 -> 0
00406a6c  PUSH ESI / LEA ECX,[EBP-0x108] / PUSH EBX / PUSH ECX
00406a75  CALL 0x6829c0 / ADD ESP,0xc                      ; memmove(local, path, offset)
00406a7d  PUSH 0x0 / LEA EDX,[EBP-0x108] / PUSH EDX / MOV byte [EBP+ESI-0x108],0
00406a8e  CALL [0x6cc1b8] / TEST EAX,EAX / JNZ 0x406abb    ; CreateDirectoryA(local, 0)
00406a98  CALL [0x6cc1b4] / CMP EAX,0xb7 / JZ 0x406aaa
00406aa5  CMP EAX,0x5 / JNZ 0x406ae3                       ; another error -> 0
00406aaa  LEA EAX,[EBP-0x108] / PUSH EAX / CALL [0x6cc1b0] ; GetFileAttributesA(local)
00406ab7  TEST AL,0x10 / JZ 0x406ae3                       ; not a directory -> 0
00406abb  PUSH 0x5c / ADD EDI,1 / PUSH EDI / CALL 0x413490 / MOV EDI,EAX
00406ac8  TEST EDI,EDI / JNZ 0x406a60                      ; the next separator
00406acc  MOV EAX,[EBP-0x10c] / POP ESI / POP EDI / POP EBX
00406ad5  MOV ECX,[EBP-4] / XOR ECX,EBP / CALL 0x681a48 / MOV ESP,EBP / POP EBP / RET
00406ae3  MOV [EBP-0x10c],0 / POP ESI / POP EDI / POP EBX / ... / RET (0x406b03)
00406aee  MOV EAX,[EBP-0x10c] / POP EDI / POP EBX / ... / RET (0x406b03)
00406b04  MOV ECX,[EBP-4] / XOR ECX,EBP / XOR EAX,EAX / POP EBX
00406b0c  CALL 0x681a48 / MOV ESP,EBP / POP EBP / RET (0x406b14)
```

The frame holds the flag word at [EBP-0x10c] (seeded to 1 at 0x406a28),
the 0x104-byte prefix buffer at [EBP-0x108] and the stack cookie at
[EBP-4]; the cookie check `FUN_00681a48` (CMP ECX,[0x749de0]) runs on the
way out. Four exits share the ladder: 0x406b04 (null path, empty path)
runs before PUSH EDI and PUSH ESI and zeroes EAX, 0x406aee (the search
finding no separator) runs after PUSH EDI and answers the flag, 0x406ae3 (a failed step)
zeroes the flag first, and 0x406acc (the separators ran out) answers the
flag as it stands.

The search is `FUN_00413490` (str_find_char, stdcall, RET 8): the first
call starts at path + 1, so a separator at index 0 is outside the walk,
and each later call starts one past the hit it just made. The offset is
the hit minus the path; the unsigned JNC at 0x406a6a leaves at 0x104 or
above, before the copy. `FUN_006829c0` (memmove: destination, source,
count) cuts the prefix into the frame buffer and 0x406a86 NUL-terminates
it, so the text the import sees ends before the separator.

The three imports are the KERNEL32.dll entries at 0x6cc1b0, 0x6cc1b4 and
0x6cc1b8 (GetFileAttributesA, GetLastError, CreateDirectoryA; the PE
import table read with pefile on 2026-12-18). A create that answers 0 is
read through GetLastError: 0xb7 (ERROR_ALREADY_EXISTS) or 5
(ERROR_ACCESS_DENIED) fall to the attribute re-check, anything else
answers 0 at the JNZ at 0x406aa8. The re-check tests AL against 0x10
(FILE_ATTRIBUTE_DIRECTORY), and the 0xFFFFFFFF GetFileAttributesA answers
for a missing name passes that test (AL = 0xFF), so a re-check fails only
on a name that exists as a file. The oracle runs str_find_char, memmove
and the cookie check for real and answers the three imports from a
scripted file system.

## Callers

`XrefsTo 0x406a10` on 2026-12-18 lists 11 call sites in nine functions;
the gaps row records two ported callers, and the caller statuses in
`build/gaps/functions.tsv` are FUN_0043c750 `ported` (module SRC) and
FUN_00457f40 `verified`, the rest `cited`.

`FUN_00405a70` at 0x405aec and 0x405b6e and `FUN_00406de0` at 0x406e3a and
0x406f04 each hold two call sites; names.tsv gives them no name.
`FUN_00406c40` at 0x406cd5 is the folder getter runtime-support.md:236-239
describes: `SHGetFolderPathA` with CSIDL 0x1c, `"\Blizzard Entertainment"`,
a trailing `\`, "the folders made by `FUN_00406a10`". `gamelogs_path`
(`FUN_0040f000`) at 0x40f05a builds the `Diablo II\GameLogs\` folder under
the personal folder (names.tsv). `FUN_00407050` at 0x407228 is the save
path getter automap.md:291-292 describes (registry "NewSavePath" / "Save
Path"); automap_index.py calls it "the directory getter". `FUN_00407570`
at 0x4075d1 holds one site, unnamed. `FUN_0043c750` at 0x43c7c4 is the
ported caller of module SRC. `FUN_00457f40` at 0x457fdf is the automap
file picker: automap.md:290-296, when the subdirectory `DAT_007a0500` is
set, "tries `<save>\<sub>\` first (made with `FUN_00406a10`) and falls
back to the save dir"; automap_index.py hooks the call as its mkdir and
logs the path. `keyconfig_file_path` (`FUN_00469650`) at 0x4696ee builds
`<save dir><account>\<user>.key` (names.tsv) and probes it.

## Reproducing

```
cd tools/emu && .venv/bin/python make_directory.py --exe /path/to/game.exe --mutation-check
```

200 cases and 10 planted defects, 18 of the cases fixed: the null path,
the empty path, the text without a separator, the separator at index 0,
the lone separator, one and two fresh prefixes, the trailing separator,
the doubled separator, the prefix existing as a directory (0xb7, the
attribute passes), the prefix existing as a file (0xb7, the attribute
fails), the denied prefix that is a directory and the denied prefix that
is a file, the missing parent (error 3, outside 0xb7 and 5), the prefix at
offset 259 (the buffer fits it), the separator at offset 260 (the gate
leaves first), the long text without a separator and the directory-then-
file pair. The oracle answers CreateDirectoryA, GetFileAttributesA and
GetLastError from a scripted file system holding dirs, files, denied and
missing name sets, runs `FUN_00413490`, `FUN_006829c0` and `FUN_00681a48` for
real, and claims the answer plus the ordered log of the prefixes the
create and the attribute calls saw.