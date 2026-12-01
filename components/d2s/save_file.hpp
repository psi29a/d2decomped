// SPDX-License-Identifier: GPL-3.0-or-later
// How a save file reaches the disk: the bytes go to <file>.tmp in the same
// folder; every write, the flush to the disk and the close are checked; only
// then is the live file replaced by a rename, and the folder synced. On any
// error the temp file is removed and the live file is left as it was.
//
// A checked std::ofstream isn't enough: a save small enough to sit in the
// stream's buffer reaches the disk only at the close, so a full disk shows up
// there, after the check, and a short temp file was renamed over the live one.
#pragma once

#include <cerrno>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <span>
#include <string>
#include <system_error>
#include <vector>

// Windows and the consoles (no fsync / O_DIRECTORY there): a checked stdio
// write, flush and close; elsewhere POSIX with fsync.
#if defined(_WIN32) || defined(__vita__) || defined(__SWITCH__)
#define D2D_SAVE_FILE_STDIO 1
#include <cstdio>
#else
#include <fcntl.h>
#include <unistd.h>
#endif

namespace d2d::d2s {

namespace detail {
inline std::string errno_text(const char* what, const std::filesystem::path& path, int code) {
    return std::string(what) + " " + path.string() + ": " + std::strerror(code) + " (errno " + std::to_string(code) + ")";
}
}  // namespace detail

// `bytes` as `file`: "" when done, else why not, and `file` is untouched.
inline std::string write_file_atomic(const std::filesystem::path& file, std::span<const std::byte> bytes) {
    namespace fs = std::filesystem;
    const fs::path tmp = file.string() + ".tmp";
#ifdef D2D_SAVE_FILE_STDIO
    std::FILE* out = std::fopen(tmp.string().c_str(), "wb");
    if (!out) return detail::errno_text("open", tmp, errno);
    int code = 0;
    if (std::fwrite(bytes.data(), 1, bytes.size(), out) != bytes.size()) code = errno ? errno : EIO;
    if (!code && std::fflush(out) != 0) code = errno ? errno : EIO;
    if (std::fclose(out) != 0 && !code) code = errno ? errno : EIO;
    if (code) {
        std::error_code error;
        fs::remove(tmp, error); (void)error;
        return detail::errno_text("write", tmp, code);
    }
#else
    const int handle = ::open(tmp.c_str(), O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0644);
    if (handle < 0) return detail::errno_text("open", tmp, errno);
    const auto fail = [&](const char* what, int code) {
        ::close(handle);
        ::unlink(tmp.c_str());
        return detail::errno_text(what, tmp, code);
    };
    for (std::size_t done = 0; done < bytes.size();) {
        const auto wrote = ::write(handle, bytes.data() + done, bytes.size() - done);
        if (wrote < 0 && errno == EINTR) continue;
        if (wrote < 0) return fail("write", errno);
        if (wrote == 0) return fail("write", EIO);
        done += std::size_t(wrote);
    }
    if (::fsync(handle) != 0) return fail("fsync", errno);
    if (::close(handle) != 0) {
        const int code = errno;
        ::unlink(tmp.c_str());
        return detail::errno_text("close", tmp, code);
    }
#endif
    std::error_code error;
    fs::rename(tmp, file, error); if (error) {
        const std::string why = error.message();
        fs::remove(tmp, error); (void)error;
        return "rename " + tmp.string() + " -> " + file.string() + ": " + why;
    }
#ifndef D2D_SAVE_FILE_STDIO
    // The rename itself reaches the disk with the folder's sync; a folder
    // that can't be synced (some filesystems) still has the whole file.
    const fs::path folder = file.has_parent_path() ? file.parent_path() : fs::path(".");
    if (const int dir = ::open(folder.c_str(), O_RDONLY | O_DIRECTORY | O_CLOEXEC); dir >= 0) {
        ::fsync(dir);
        ::close(dir);
    }
#endif
    return {};
}

inline std::string write_file_atomic(const std::filesystem::path& file, const std::vector<std::byte>& bytes) {
    return write_file_atomic(file, std::span<const std::byte>(bytes));
}

}  // namespace d2d::d2s
