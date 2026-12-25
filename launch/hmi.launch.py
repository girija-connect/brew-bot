"""
ros2 launch brew_bot hmi.launch.py              # sim + Nav2 + web HMI
ros2 launch brew_bot hmi.launch.py rviz:=true   #  with RViz
"""
import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    launch_dir = os.path.join(get_package_share_directory('brew_bot'), 'launch')
    cafe = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(os.path.join(launch_dir, 'cafe.launch.py')),
        launch_arguments={'waiter': 'false', 'rviz': LaunchConfiguration('rviz')}.items())
    hmi = Node(package='brew_bot', executable='cafe_hmi.py', output='screen',
               parameters=[{'use_sim_time': True}])
    rviz = DeclareLaunchArgument('rviz', default_value='false', description='also open RViz')
    return LaunchDescription([rviz, cafe, hmi])