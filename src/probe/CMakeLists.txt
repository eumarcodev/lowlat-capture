add_library(lowlat_stamp STATIC stamp.cpp stamp.h)
target_include_directories(lowlat_stamp PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})

add_executable(lowlat-probe
    main.cpp
    clock.h
    generator.cpp generator.h
    capture.h
    capture_mf.cpp
    capture_dshow.cpp
    report.cpp report.h)

target_link_libraries(lowlat-probe PRIVATE
    lowlat_stamp
    d3d11 dxgi
    mfplat mf mfreadwrite mfuuid
    strmiids
    ole32 oleaut32 advapi32 user32)

target_compile_definitions(lowlat-probe PRIVATE _CRT_SECURE_NO_WARNINGS)
