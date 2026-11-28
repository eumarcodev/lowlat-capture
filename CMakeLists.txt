cmake_minimum_required(VERSION 3.25)

project(lowlat_capture
    VERSION 0.4.0
    DESCRIPTION "Low-latency UVC capture tools for Windows"
    LANGUAGES CXX)

if(NOT WIN32)
    message(FATAL_ERROR "lowlat-capture targets Windows only")
endif()

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

if(MSVC)
    add_compile_options(/W4 /permissive- /utf-8 /EHsc /Zc:__cplusplus)
    add_compile_definitions(UNICODE _UNICODE NOMINMAX)
endif()

enable_testing()

foreach(dir src/probe src/viewer tests)
    if(EXISTS ${CMAKE_CURRENT_SOURCE_DIR}/${dir}/CMakeLists.txt)
        add_subdirectory(${dir})
    endif()
endforeach()
