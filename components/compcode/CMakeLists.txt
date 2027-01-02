# SPDX-License-Identifier: GPL-3.0-or-later
# Header-only rebuild of D2's composite component table (appearance byte -> DCC code).
add_library(compcode STATIC compcode.cpp)
target_include_directories(compcode PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(compcode PUBLIC txt)
target_compile_features(compcode PUBLIC cxx_std_${CMAKE_CXX_STANDARD})
