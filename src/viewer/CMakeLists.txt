add_executable(lowlat-view
    main.cpp
    renderer.cpp renderer.h)

target_link_libraries(lowlat-view PRIVATE
    lowlat_capture
    d3d11 dxgi d3dcompiler gdi32
    user32)

target_compile_definitions(lowlat-view PRIVATE _CRT_SECURE_NO_WARNINGS)
