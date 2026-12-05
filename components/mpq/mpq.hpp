// SPDX-License-Identifier: GPL-3.0-or-later
// D2Decomp MPQ reader — thin RAII wrapper over StormLib.
//
// Two types: Archive (one .mpq) and Stack (search across many in push order,
// first-match wins). Priority ordering matches the D2 model documented in
// research: patch archives pushed first, base archives after.
//
// Header-only. No exceptions on missing files — use try_read; read() throws
// only when the file exists but the read itself fails (I/O error, decompress
// failure). Constructor throws when the archive won't open at all.
#pragma once

#include "bnpatch.hpp"

#include <log.hpp>

#include <StormLib.h>
#include <StormPort.h>

#include <algorithm>
#include <cctype>
#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <functional>
#include <ios>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>
#include <system_error>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>

namespace d2d::mpq {

// A file opened for streaming reads (videos: the D2 intro is 94 MB).
// Only for plain archive files, not installer entries.
class File {
public:
    File() = default;
    explicit File(HANDLE file) : file_(file) {}
    File(File&& other) noexcept : file_(std::exchange(other.file_, nullptr)) {}
    File& operator=(File&& other) noexcept { if (this != &other) { close(); file_ = std::exchange(other.file_, nullptr); } return *this; }
    ~File() { close(); }
    [[nodiscard]] std::uint64_t size() const {
        DWORD high = 0;
        const DWORD low = SFileGetFileSize(file_, &high);
        return std::uint64_t(high) << 32 | low;
    }
    // Bytes read (0 at the end).
    std::size_t read(void* buf, std::size_t count) {
        DWORD got = 0;
        SFileReadFile(file_, buf, DWORD(count), &got, nullptr);
        return got;
    }
    // Absolute position; returns the new one.
    std::uint64_t seek(std::uint64_t pos) {
        LONG high = LONG(pos >> 32);
        return SFileSetFilePointer(file_, LONG(pos & 0xffffffffu), &high, FILE_BEGIN) | std::uint64_t(DWORD(high)) << 32;
    }
private:
    void close() { if (file_) SFileCloseFile(file_); file_ = nullptr; }
    HANDLE file_ = nullptr;
};

class Archive {
public:
    explicit Archive(const std::filesystem::path& path) {
        // StormLib's TCHAR is wchar_t on Windows when UNICODE is defined, char otherwise.
        // Lookups are by name (hash), so the (listfile) / (attributes) StormLib
        // would parse on open aren't needed: skipping them took startup's
        // game data from ~900 ms to ~180 ms.
        if (!SFileOpenArchive(path.string<TCHAR>().c_str(), 0,
                              MPQ_OPEN_READ_ONLY | STREAM_FLAG_READ_ONLY | MPQ_OPEN_NO_LISTFILE | MPQ_OPEN_NO_ATTRIBUTES,
                              &handle_)) {
            throw std::runtime_error("MPQ open failed: " + path.string());
        }
    }
    ~Archive() { if (handle_) SFileCloseArchive(handle_); }

    Archive(const Archive&) = delete;
    Archive& operator=(const Archive&) = delete;

    Archive(Archive&& other) noexcept
        : handle_(std::exchange(other.handle_, nullptr)), remap_(std::move(other.remap_)),
          root_(std::move(other.root_)), serves_(std::move(other.serves_)) {}

    Archive& operator=(Archive&& other) noexcept {
        if (this != &other) {
            if (handle_) SFileCloseArchive(handle_);
            handle_ = std::exchange(other.handle_, nullptr);
            remap_ = std::move(other.remap_);
            root_ = std::move(other.root_);
            serves_ = std::move(other.serves_);
        }
        return *this;
    }

    // Loose files in a folder read as if they were an archive: Storm's
    // direct access (game.exe -direct, switches.md). "data\global\excel\gems.txt"
    // is <root>/data/global/excel/gems.txt, each part of the name matched
    // without regard to case, as Windows matches it. Looked up on every
    // read, as Storm does, so a file written later is seen. A name `serves`
    // turns down (it gets key(name)) is left to the archives below. No
    // streaming (open): a loose video plays from the MPQs.
    [[nodiscard]] static Archive directory(const std::filesystem::path& root,
                                           std::function<bool(std::string_view)> serves = {}) {
        std::error_code error;
        if (!std::filesystem::is_directory(root, error)) throw std::runtime_error("not a folder: " + root.string());
        Archive archive;
        archive.root_ = root;
        archive.serves_ = std::move(serves);
        return archive;
    }

    [[nodiscard]] bool is_directory() const noexcept { return !root_.empty(); }

    // A Blizzard patch installer (LODPatch_114d.exe: an MPQ appended to an
    // exe) read as the patch_d2.mpq it would install. Files sit flat in the
    // archive; patch.lst maps game paths to them
    // ("data\global\excel\armor.txt;armor.txt;0x0", ENG patchstring.tbl =
    // patchstring~01.tbl)
    // and each carries a 24-byte header:
    //   u16 size (24), u8 4, u8 stored (1 = raw, 0 = delta),
    //   u32 CRC-32 of the base file, u32 base size, u32 output size,
    //   u64 filetime.
    // Raw entries (stored = 1) come back directly; the rest are BNUpdate
    // deltas against the same file in the base MPQs, which Stack applies
    // (bnpatch.hpp) — Archive alone can't see the base.
    [[nodiscard]] static Archive installer(const std::filesystem::path& path) {
        Archive archive(path);
        const auto lst = archive.try_read("patch.lst");
        if (!lst) throw std::runtime_error("not a patch installer: " + path.string());
        std::string_view all(reinterpret_cast<const char*>(lst->data()), lst->size());
        while (!all.empty()) {
            auto line = all.substr(0, all.find('\n'));
            all.remove_prefix(std::min(all.size(), line.size() + 1));
            if (!line.empty() && line.back() == '\r') line.remove_suffix(1);
            const auto first_semicolon = line.find(';');
            if (first_semicolon == line.npos) continue;
            const auto second_semicolon = line.find(';', first_semicolon + 1);
            archive.remap_.emplace(key(line.substr(0, first_semicolon)),
                             std::string(line.substr(first_semicolon + 1, second_semicolon == line.npos ? second_semicolon : second_semicolon - first_semicolon - 1)));
        }
        return archive;
    }

    [[nodiscard]] bool is_installer() const noexcept { return !remap_.empty(); }

    [[nodiscard]] bool installer_lists(std::string_view name) const { return remap_.contains(key(name)); }

    // Installer only: the entry for a game path, 24-byte header included.
    [[nodiscard]] std::optional<std::vector<std::byte>>
    installer_entry(std::string_view name) const {
        const auto found = remap_.find(key(name));
        if (found == remap_.end()) return std::nullopt;
        return read_raw(found->second);
    }

    [[nodiscard]] bool contains(std::string_view name) const {
        if (is_directory()) return loose(name).has_value();
        if (!remap_.empty()) return try_read(name).has_value();
        return SFileHasFile(handle_, std::string(name).c_str());
    }

    // Returns the decompressed file bytes. Throws if the file is missing OR
    // the read fails — callers who tolerate absence should use try_read.
    [[nodiscard]] std::vector<std::byte> read(std::string_view name) const {
        auto data = try_read(name);
        if (!data) throw std::runtime_error("MPQ file not found: " + std::string(name));
        return std::move(*data);
    }

    [[nodiscard]] std::optional<std::vector<std::byte>>
    try_read(std::string_view name) const {
        if (is_directory()) {
            const auto path = loose(name);
            if (!path) return std::nullopt;
            std::ifstream file(*path, std::ios::binary | std::ios::ate);
            std::vector<std::byte> bytes;
            if (file) {
                bytes.resize(std::size_t(file.tellg()));
                file.seekg(0);
                file.read(reinterpret_cast<char*>(bytes.data()), std::streamsize(bytes.size()));
            }
            if (!file) throw std::runtime_error("read failed: " + path->string());
            return bytes;
        }
        if (!remap_.empty()) {
            const auto found = remap_.find(key(name));
            if (found == remap_.end()) return std::nullopt;
            auto raw = read_raw(found->second);
            if (!raw || raw->size() < 24) return std::nullopt;
            const auto byte_at = [&](std::size_t offset) { return std::uint8_t((*raw)[offset]); };
            const std::uint32_t len = byte_at(12) | byte_at(13) << 8 | byte_at(14) << 16 | std::uint32_t(byte_at(15)) << 24;
            if ((byte_at(0) | byte_at(1) << 8) != 24 || byte_at(3) != 1 || 24 + std::size_t(len) > raw->size())
                return std::nullopt;   // compressed entry: not decodable yet
            return std::vector<std::byte>(raw->begin() + 24, raw->begin() + 24 + len);
        }
        return read_raw(name);
    }

    [[nodiscard]] std::optional<File> open(std::string_view name) const {
        if (!remap_.empty() || is_directory()) return std::nullopt;
        HANDLE file{};
        if (!SFileOpenFileEx(handle_, std::string(name).c_str(), 0, &file)) return std::nullopt;
        return File(file);
    }

    // Case/slash-insensitive lookup key, like MPQ name hashing.
    static std::string key(std::string_view name) {
        std::string normalised(name);
        for (auto& letter : normalised) letter = letter == '/' ? '\\' : char(std::tolower((unsigned char)letter));
        return normalised;
    }

private:
    Archive() = default;

    // The loose file for a name, under root_: each part of it matched
    // without regard to case, the exact spelling tried first. Folders whose
    // names differ in case only (data and Data; Windows can't have both)
    // are all searched, in that order. Empty, ".", ".." and drive parts
    // never match, so nothing outside root_ is read.
    [[nodiscard]] std::optional<std::filesystem::path> loose(std::string_view name) const {
        const std::string wanted = key(name);   // same length as name
        if (wanted.empty() || (serves_ && !serves_(wanted))) return std::nullopt;
        return loose_under(root_, name, wanted, 0);
    }

    // The rest of the name from `from`, under `folder`.
    [[nodiscard]] static std::optional<std::filesystem::path>
    loose_under(const std::filesystem::path& folder, std::string_view name, std::string_view wanted, std::size_t from) {
        const std::size_t end = std::min(wanted.find('\\', from), wanted.size());
        const std::string_view part = wanted.substr(from, end - from);
        if (part.empty() || part == "." || part == ".." || part.find(':') != part.npos) return std::nullopt;
        const bool last = end == wanted.size();
        std::error_code error;
        auto found = [&](const std::filesystem::path& path) -> std::optional<std::filesystem::path> {
            if (last) return std::filesystem::is_regular_file(path, error) ? std::optional(path) : std::nullopt;
            return std::filesystem::is_directory(path, error) ? loose_under(path, name, wanted, end + 1) : std::nullopt;
        };
        const auto exact = folder / std::string(name.substr(from, end - from));
        if (auto hit = found(exact)) return hit;
        for (std::filesystem::directory_iterator it(folder, error), done; !error && it != done; it.increment(error)) {
            const auto entry = it->path().filename().generic_u8string();
            if (it->path() == exact || key(std::string_view(reinterpret_cast<const char*>(entry.data()), entry.size())) != part) continue;
            if (auto hit = found(it->path())) return hit;
        }
        return std::nullopt;
    }

    [[nodiscard]] std::optional<std::vector<std::byte>>
    read_raw(std::string_view name) const {
        const std::string namez(name);
        HANDLE file{};
        if (!SFileOpenFileEx(handle_, namez.c_str(), 0, &file)) {
            // StormLib 9.31 renamed its error accessor. Its Windows DLL doesn't
            // export the new name (DllMain.def), which there only wraps the
            // Win32 error anyway. An existence check cannot distinguish a
            // corrupt entry from a missing one: it runs the same validation as
            // the open.
#if !defined(_WIN32) && STORMLIB_VERSION >= 0x091F
            if (SErrGetLastError() == ERROR_FILE_NOT_FOUND) return std::nullopt;
#else
            if (::GetLastError() == ERROR_FILE_NOT_FOUND) return std::nullopt;
#endif
            throw std::runtime_error("MPQ open failed: " + namez);
        }
        const DWORD size = SFileGetFileSize(file, nullptr);
        std::vector<std::byte> buf(size);
        DWORD got = 0;
        const bool ok = SFileReadFile(file, buf.data(), size, &got, nullptr)
                     && got == size;
        SFileCloseFile(file);
        if (!ok) throw std::runtime_error("MPQ read failed: " + namez);
        return buf;
    }

    HANDLE handle_ = nullptr;
    std::unordered_map<std::string, std::string> remap_;   // installer only
    std::filesystem::path root_;                             // directory only
    std::function<bool(std::string_view)> serves_;           // directory only
};

// Every file in the archive at `path` read through, decompressed, and
// checked against its sector CRCs / (attributes) CRC32 and MD5 where the
// archive has them (SFileVerifyFile; of D2's, only d2exp, d2xtalk and
// d2xmusic carry (attributes), CRC32s only). Names unknown to the archive's
// listfile (d2video.mpq has none) come back as StormLib's File00000000.xxx.
// `progress` gets each file's packed size; false from it stops early.
// Throws when the archive won't open.
struct Verified {
    std::size_t files = 0;
    std::vector<std::string> damaged;
};
[[nodiscard]] inline Verified verify(const std::filesystem::path& path,
                                     const std::function<bool(std::uint64_t)>& progress) {
    HANDLE archive{};
    if (!SFileOpenArchive(path.string<TCHAR>().c_str(), 0, MPQ_OPEN_READ_ONLY | STREAM_FLAG_READ_ONLY, &archive))
        throw std::runtime_error("MPQ open failed: " + path.string());
    Verified result;
    SFILE_FIND_DATA found{};
    HANDLE find = SFileFindFirstFile(archive, "*", &found, nullptr);
    for (bool more = find != nullptr; more; more = SFileFindNextFile(find, &found)) {
        const std::string_view name = found.cFileName;
        if (name == "(listfile)" || name == "(attributes)" || name == "(signature)") continue;
        ++result.files;
        // LoD's (attributes) CRC32s for WAVs are of the WAV before its lossy
        // ADPCM packing, so they never match (bugs.md); the read still counts.
        const DWORD ignore = name.ends_with(".wav") || name.ends_with(".WAV") ? VERIFY_FILE_CHECKSUM_ERROR : 0;
        if (SFileVerifyFile(archive, found.cFileName, SFILE_VERIFY_ALL) & VERIFY_FILE_ERROR_MASK & ~ignore)
            result.damaged.emplace_back(name);
        if (!progress(found.dwCompSize)) break;
    }
    if (find) SFileFindClose(find);
    SFileCloseArchive(archive);
    return result;
}

class Stack {
public:
    // Highest priority first. D2 pushes patch_d2.mpq before base archives.
    void push(const std::filesystem::path& path) { archives_.emplace_back(path); sources_.push_back({path, Kind::mpq, {}}); }
    void push_installer(const std::filesystem::path& path) {
        archives_.push_back(Archive::installer(path));
        sources_.push_back({path, Kind::installer, {}});
    }
    // A folder of loose files (Archive::directory).
    void push_directory(const std::filesystem::path& path, std::function<bool(std::string_view)> serves = {}) {
        archives_.push_back(Archive::directory(path, serves));
        sources_.push_back({path, Kind::directory, std::move(serves)});
    }
    // The same archives opened again: handles for another thread
    // (StormLib's aren't shared across threads).
    [[nodiscard]] Stack reopen() const {
        Stack copy;
        for (const auto& source : sources_) {
            if (source.kind == Kind::installer) copy.push_installer(source.path);
            else if (source.kind == Kind::directory) copy.push_directory(source.path, source.serves);
            else copy.push(source.path);
        }
        return copy;
    }

    [[nodiscard]] bool empty() const noexcept { return archives_.empty(); }
    [[nodiscard]] std::size_t size() const noexcept { return archives_.size(); }

    [[nodiscard]] bool contains(std::string_view name) const {
        for (const auto& archive : archives_) if (archive.contains(name)) return true;
        return false;
    }

    [[nodiscard]] std::vector<std::byte> read(std::string_view name) const {
        auto data = try_read(name);
        if (!data) throw std::runtime_error((failed_.contains(Archive::key(name)) ? "MPQ read failed: " : "MPQ stack: file not found: ")
                                            + std::string(name));
        return std::move(*data);
    }

    // First archive that has the file wins. An installer's delta entry is
    // applied to the file from the archives below it; when that base
    // doesn't match (CRC/size), the lookup falls through to the base unless
    // strict_installer is set for patch generation.
    // A file that's there but won't read (a damaged MPQ) is logged once and
    // from then on is missing: no retry each time a sound or frame wants it.
    [[nodiscard]] std::optional<std::vector<std::byte>>
    try_read(std::string_view name, bool strict_installer = false) const {
        if (failed_.contains(Archive::key(name))) return std::nullopt;
        try {
            return find(name, strict_installer);
        } catch (const InstallerMismatch& error) {   // not damage: a later plain read still gets the base
            d2d::log::warn("{}.", error.what());
            return std::nullopt;
        } catch (const std::exception& error) {
            failed_.insert(Archive::key(name));
            d2d::log::warn("{}. A damaged MPQ? Run Verify files in the launcher. Not read again this run.", error.what());
            return std::nullopt;
        }
    }

    // There but unreadable: try_read logged it already.
    [[nodiscard]] bool failed(std::string_view name) const { return failed_.contains(Archive::key(name)); }

    // First plain archive that has the file, for streaming.
    [[nodiscard]] std::optional<File> open(std::string_view name) const {
        for (const auto& archive : archives_)
            if (auto file = archive.open(name)) return file;
        return std::nullopt;
    }

private:
    // A strict read's listed delta that doesn't apply; the files themselves read fine.
    struct InstallerMismatch : std::runtime_error { using std::runtime_error::runtime_error; };

    [[nodiscard]] std::optional<std::vector<std::byte>>
    find(std::string_view name, bool strict_installer) const {
        for (std::size_t i = 0; i < archives_.size(); ++i) {
            const auto& archive = archives_[i];
            if (auto data = archive.try_read(name)) return data;
            if (!archive.is_installer()) continue;
            const auto entry = archive.installer_entry(name);
            if (!entry) {
                if (strict_installer && archive.installer_lists(name)) throw InstallerMismatch("installer entry missing: " + std::string(name));
                continue;
            }
            for (std::size_t j = i + 1; j < archives_.size(); ++j)
                if (auto base = archives_[j].try_read(name)) {
                    if (auto out = bnpatch::apply(*entry, *base)) return out;
                    break;
                }
            if (strict_installer) throw InstallerMismatch("installer delta failed: " + std::string(name));
        }
        return std::nullopt;
    }

    std::vector<Archive> archives_;
    enum class Kind { mpq, installer, directory };
    struct Source {
        std::filesystem::path path;
        Kind kind;
        std::function<bool(std::string_view)> serves;   // directory only
    };
    std::vector<Source> sources_;   // what was pushed
    // Keys of files that failed to read. Mutable from const reads: a Stack
    // is one thread's, like its StormLib handles (reopen for another).
    mutable std::unordered_set<std::string> failed_;
};

}  // namespace d2d::mpq
