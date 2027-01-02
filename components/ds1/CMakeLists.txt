# SPDX-License-Identifier: GPL-3.0-or-later
add_library(ds1 STATIC ds1.cpp)
target_include_directories(ds1 PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
target_compile_features(ds1 PUBLIC cxx_std_${CMAKE_CXX_STANDARD})
