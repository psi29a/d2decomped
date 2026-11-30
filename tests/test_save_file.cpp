// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: components/d2s
// write_file_atomic (save_file.hpp) replaces a file whole or not at all: a
// write that fails (RLIMIT_FSIZE, so write(2) answers EFBIG on a real
// filesystem, as a full disk answers ENOSPC) leaves the live file
// byte-identical and no temp file.
#include <save_file.hpp>

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <ios>
#include <iterator>
#include <string>
#include <vector>

#ifndef _WIN32
#include <csignal>
#include <sys/resource.h>
#include <unistd.h>
#endif

namespace fs = std::filesystem;

static std::vector<std::byte> read_all(const fs::path& path) {
    std::ifstream stream(path, std::ios::binary);
    std::vector<char> raw{ std::istreambuf_iterator<char>(stream), {} };
    std::vector<std::byte> out(raw.size());
    for (std::size_t i = 0; i < raw.size(); ++i) out[i] = std::byte(raw[i]);
    return out;
}
static std::vector<std::byte> bytes_of(std::size_t size, unsigned seed) {
    std::vector<std::byte> out(size);
    for (std::size_t i = 0; i < size; ++i) out[i] = std::byte((seed + i * 7) & 0xff);
    return out;
}

int main() {
#ifdef _WIN32
    const std::string id = "w";
#else
    const std::string id = std::to_string(::getpid());
#endif
    const auto dir = fs::temp_directory_path() / ("d2d_save_file_" + id);
    fs::remove_all(dir);
    fs::create_directories(dir);
    const auto file = dir / "Hero.d2s", tmp = dir / "Hero.d2s.tmp";

    // A first save, then one over it: the file is the new bytes, no temp file left.
    const auto first = bytes_of(1500, 1), second = bytes_of(1700, 2);
    assert(d2d::d2s::write_file_atomic(file, first).empty());
    assert(read_all(file) == first && !fs::exists(tmp));
    assert(d2d::d2s::write_file_atomic(file, second).empty());
    assert(read_all(file) == second && !fs::exists(tmp));

#ifndef _WIN32
    // A write that fails: the file size limit below the new save's size.
    std::signal(SIGXFSZ, SIG_IGN);
    rlimit old{};
    getrlimit(RLIMIT_FSIZE, &old);
    rlimit low = old;
    low.rlim_cur = 1024;
    if (setrlimit(RLIMIT_FSIZE, &low) == 0) {
        const auto why = d2d::d2s::write_file_atomic(file, bytes_of(4096, 9));
        setrlimit(RLIMIT_FSIZE, &old);
        assert(!why.empty() && why.find("Hero.d2s.tmp") != std::string::npos);
        assert(read_all(file) == second && !fs::exists(tmp));
    }
#endif
    std::printf("save_file: ok\n");
    fs::remove_all(dir);
    return 0;
}
