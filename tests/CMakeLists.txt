add_executable(stamp_test stamp_test.cpp)
target_link_libraries(stamp_test PRIVATE lowlat_stamp)
add_test(NAME stamp_test COMMAND stamp_test)

add_executable(motion_test motion_test.cpp)
target_link_libraries(motion_test PRIVATE lowlat_stamp)
add_test(NAME motion_test COMMAND motion_test)
