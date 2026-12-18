# FUN_00407050 — `save_path_resolve`

The save folder. character-save-read.md:15 records the call as `MOV EDX,0x400`
/ `LEA ECX,[EBP-0x5f4]` / `CALL FUN_00407050` (the save folder into the first
local, its size in EDX), char-select.md:205 walks the folder it fills for
`*.d2s`, automap.md:292 and frontend-mainmenus.md:142 read it as the save
directory, and player-frontier.md:100 has `d2s_file_load` build `%s%s.d2s` from
it. `XrefsTo 0x407050` on 2026-12-18 lists sixteen call sites.

## Shape

Read from `0x407050..0x407250`, 2026-12-18.

```text
fastcall, plain RET — ECX the caller's buffer, EDX its size;
[ebp-0x210] the size, [ebp-0x20c] a 0x104 local, [ebp-0x108] a second 0x104 local
0040707c  buffer[0] = 0
0040707f  FUN_00414e50("Diablo II", "NewSavePath", 1, buffer, size)
00407084  that read answered 1 -> the tail at 0x40719f
0040708c  GetLastError() != 2 -> the tail
0040709b  FUN_00414e50("Diablo II", "Save Path", 0, local1, 0x104)
004070b8  that read answered 0 -> the tail
004070d0  the strlen loop; local1's last byte cut when it is '\'
004070f5  GetFileAttributesA(local1): -1 -> the tail, no 0x10 bit -> the tail
00407117  user_dir_path(local2, 0x104): 0 -> the tail
00407128  FUN_00406de0(local1, local2)
0040712d  1 -> FUN_004135d0(buffer, local1, size), the tail
          otherwise a trailing '\' goes on local2, skipped when the string
          already ends in one or when its length + 1 is 0x104
00407186  FUN_00415070("Diablo II", "NewSavePath", 1, local2)
0040719a  FUN_004135d0(buffer, local2, size)
0040719f  the tail: GetFileAttributesA(buffer)
          -1 -> buffer[0] = 0 and the refill block at 0x4071b5
          buffer[0] != 0 -> 0x4071fb
004071bd  the refill: user_dir_path(buffer, size), the same trailing '\' fixup
          on buffer (skipped when the size is 0), then
          FUN_00415070("Diablo II", "NewSavePath", 1, buffer)
004071fb  the size is 0 -> the epilogue at 0x40723e, which answers 0
00407205  the fixup once more; a length of strlen + 1 == size jumps to that
          epilogue, otherwise FUN_00406a10(buffer) runs and the epilogue at
          0x40722d answers what it left
```

Both epilogues call `__security_check_cookie` (`0x681a48`) with the cookie at
`[0x749de0]`.

## The two registry values

`FUN_00414e50` is the registry read the `Diablo II` key family uses
(unnamed-frontier.md gives `install_path_get` the same call for `InstallPath`);
it takes five stack words and answers 0 when `reg_load_value` (`FUN_00414b00`)
misses, so the second read only runs when the first missed with
`ERROR_FILE_NOT_FOUND`. The write is `reg_set_string` (`FUN_00415070`, four
stack words: the key, the value, the flag 1 and the string), which measures the
string with `FUN_00413750` and hands it to `reg_set_value` (`FUN_00414c70`) as
type 1.

The folder the fallback read returns is checked as a directory before it is
used, and its trailing backslash is cut before the check, so `GetFileAttributesA`
sees the folder name itself.

## The move

`FUN_00406de0` takes the old folder in ECX and the new one in EDX. It copies
the new one, cuts it at a backslash, makes that folder chain with `FUN_00406a10`
(the maker automap.md:294 and runtime-support.md:238 describe), then calls
`MoveFileA(old, new)` and answers 2 on success. When the move fails it looks at
the old folder: still there answers 1, gone with `ERROR_FILE_NOT_FOUND` answers
2, and a directory answers after a `FindFirstFileA` walk that recurses into
`FUN_00406de0` for each child. So the 1 at `0x40712d` keeps the folder the
registry already named and copies it into the caller's buffer, and the other
answer writes the per-user folder back as `NewSavePath` first.

`user_dir_path` (`FUN_00406d30`, runtime-support.md:69 lists this function as
its only caller) fills its buffer through `SHGetKnownFolderPath` plus
`"Diablo II"`, or `SHGetFolderPathA` with CSIDL 5 plus `"Diablo II\Save"`, and
answers 0 for a zero size.

## The callers

| call site | caller |
| --- | --- |
| `00410810` | `FUN_004107f0` |
| `00430bd4` | `d2d_title_rules_title_single_player_creates` |
| `00431f84` | `FUN_00431f70` |
| `00434e27` | `FUN_00434e00` |
| `00436a17` | `FUN_004369f0` |
| `00438f8f` | `d2d_save_list_retail_save_filename` |
| `0043c6c7` | `FUN_0043c6b0` |
| `0043c78f` | `FUN_0043c750` |
| `0043c8e5` | `FUN_0043c8a0` |
| `0043cabb` | `FUN_0043caa0` |
| `00457fa3` | `FUN_00457f40` |
| `0045c5bb` | `FUN_0045c520` |
| `004696b5` | `d2d_keyconfig_file_path` |
| `0047807d` | `character_save_read` (`FUN_00478040`, a 0x400 buffer) |
| `00532275` | `FUN_00532240` |
| `005343e6` | `d2s_file_load` (`FUN_005343a0`) |

## The oracle

`tools/emu/save_path_resolve.py` allocates the caller's buffer filled with
0xCC, so the `buffer[0] = 0` at `0x40707c` shows in the compared bytes. The
registry read, the registry write, `user_dir_path`, the move and the folder
maker are hooked and answer from the case; `GetFileAttributesA` and
`GetLastError` are answered through their import slots, the first drawing its
answer in call order so the frame local and the caller's buffer get theirs.
`FUN_004135d0` and `FUN_00413750` run as game.exe wrote them, so the copies the
oracle compares are the ones the real copy produces. The stack is cleared before
each run: at `0x4070db` the code reads the byte below the frame local when the
`Save Path` value is empty. The observables are the ordered calls, the caller's
buffer, ESP and EIP. Thirty-five planted model defects are checked: the opening
zero and the first read's flags, answer and write, the two gates and the error
value, the fallback read's flags and size, the trailing-backslash cut, the
attribute checks, the per-user folder's size and answer, the move's two
answers, the two copies, the backslash fixups and their two guards, the value
name and flag of both writes, the refill's size gate and the last block's size
gate.

Checked with `cd tools/emu && .venv/bin/python save_path_resolve.py --exe
/path/to/game.exe --mutation-check` on 2026-12-18: 200 cases ok and 35 mutants
caught, and the same at `--count 1`.