add_library(lowlat_stamp STATIC stamp.cpp stamp.h motion.cpp motion.h)
target_include_directories(lowlat_stamp PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})

# Capture backends, shared by lowlat-probe and lowlat-view.
add_library(lowlat_capture STATIC
    capture.h
    clock.h
    capture_mf.cpp
    capture_dshow.cpp)
target_include_directories(lowlat_capture PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(lowlat_capture PUBLIC
    lowlat_stamp
    mfplat mf mfreadwrite mfuuid
    strmiids
    ole32 oleaut32)
target_compile_definitions(lowlat_capture PRIVATE _CRT_SECURE_NO_WARNINGS)

add_executable(lowlat-probe
    main.cpp
    generator.cpp generator.h
    report.cpp report.h)

target_link_libraries(lowlat-probe PRIVATE
    lowlat_capture
    d3d11 dxgi
    advapi32 user32)

target_compile_definitions(lowlat-probe PRIVATE _CRT_SECURE_NO_WARNINGS)
