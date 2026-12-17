cmake_minimum_required(VERSION 3.8)
project(brew_bot)

find_package(ament_cmake REQUIRED)

install(
  DIRECTORY launch urdf worlds meshes maps config rviz
  DESTINATION share/${PROJECT_NAME}
)

install(
  PROGRAMS
    scripts/cafe_waiter.py
    scripts/order.py
  DESTINATION lib/${PROJECT_NAME}
)

ament_package()