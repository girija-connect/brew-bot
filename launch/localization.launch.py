# Localization only: map_server + AMCL (map->odom)

import os
import yaml
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, GroupAction
from launch.conditions import IfCondition
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue
from nav2_common.launch import RewrittenYaml


def generate_launch_description():
    pkg = get_package_share_directory('brew_bot')
    with open(os.path.join(pkg, 'config', 'locations.yaml')) as f:
        home = yaml.safe_load(f)['home']

    use_sim_time = LaunchConfiguration('use_sim_time')
    sim_time_param = ParameterValue(use_sim_time, value_type=bool)

    args = [
        DeclareLaunchArgument('use_sim_time', default_value='true'),
        DeclareLaunchArgument('run_amcl', default_value='true', description='map_server + AMCL'),
        DeclareLaunchArgument('map', default_value=os.path.join(pkg, 'maps', 'cafe_map.yaml')),
        DeclareLaunchArgument('amcl_params', default_value=os.path.join(pkg, 'config', 'amcl.yaml')),
        DeclareLaunchArgument('x_pose', default_value=str(home['x'])),
        DeclareLaunchArgument('y_pose', default_value=str(home['y'])),
        DeclareLaunchArgument('yaw', default_value=str(home['yaw'])),
    ]

    amcl_params = RewrittenYaml(
        source_file=LaunchConfiguration('amcl_params'),
        root_key='',
        param_rewrites={
            'use_sim_time': use_sim_time,
            'x': LaunchConfiguration('x_pose'),
            'y': LaunchConfiguration('y_pose'),
            'yaw': LaunchConfiguration('yaw'),
        },
        convert_types=True)

    amcl_group = GroupAction(
        condition=IfCondition(LaunchConfiguration('run_amcl')),
        actions=[
            Node(package='nav2_map_server', executable='map_server', name='map_server',
                 output='screen',
                 parameters=[{'use_sim_time': sim_time_param,
                              'yaml_filename': LaunchConfiguration('map')}]),
            Node(package='nav2_amcl', executable='amcl', name='amcl', output='screen',
                 parameters=[amcl_params]),
            Node(package='nav2_lifecycle_manager', executable='lifecycle_manager',
                 name='lifecycle_manager_localization', output='screen',
                 parameters=[{'use_sim_time': sim_time_param,
                              'autostart': True,
                              'node_names': ['map_server', 'amcl']}]),
        ])

    return LaunchDescription(args + [amcl_group])