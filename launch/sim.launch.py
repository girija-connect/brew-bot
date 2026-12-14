import os
import yaml

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, ExecuteProcess, TimerAction
from launch.conditions import IfCondition, UnlessCondition
from launch.substitutions import Command, LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue

def generate_launch_description():
    pkg = get_package_share_directory('brew_bot')
    world = LaunchConfiguration('world')

    # Spawn at the 'home' pose from config/locations.yaml.
    with open(os.path.join(pkg, 'config', 'locations.yaml')) as f:
        home = yaml.safe_load(f)['home']
    gui = LaunchConfiguration('gui')

    xacro_file = os.path.join(pkg, 'urdf', 'cafe_bot.urdf.xacro')  # URDF file keeps its original name
    robot_description = ParameterValue(Command(['xacro ', xacro_file, ' mesh_dir:=file://', os.path.join(pkg, 'meshes')]), value_type=str)

    args = [
        DeclareLaunchArgument('world', default_value=os.path.join(pkg, 'worlds', 'cafe.sdf')),
        DeclareLaunchArgument('gui', default_value='true',
                              description='false = headless (server only)'),
        DeclareLaunchArgument('x_pose', default_value=str(home['x'])),
        DeclareLaunchArgument('y_pose', default_value=str(home['y'])),
        DeclareLaunchArgument('yaw', default_value=str(home['yaw'])),
    ]

    # Ignition Gazebo (Fortress): -r = start running immediately
    gz_gui = ExecuteProcess(
        cmd=['ign', 'gazebo', '-r', '-v', '2', world],
        output='screen', condition=IfCondition(gui))
    gz_headless = ExecuteProcess(
        cmd=['ign', 'gazebo', '-r', '-s', '--headless-rendering', '-v', '2', world],
        output='screen', condition=UnlessCondition(gui))

    rsp = Node(
        package='robot_state_publisher', executable='robot_state_publisher',
        output='screen',
        parameters=[{'robot_description': robot_description, 'use_sim_time': True}])

    spawn = TimerAction(period=5.0, actions=[Node(
        package='ros_gz_sim', executable='create', output='screen',
        arguments=['-world', 'cafe', '-topic', 'robot_description', '-name', 'brew_bot',
                   '-x', LaunchConfiguration('x_pose'), '-y', LaunchConfiguration('y_pose'),
                   '-z', '0.02', '-Y', LaunchConfiguration('yaw')])])

    bridge = Node(
        package='ros_gz_bridge', executable='parameter_bridge', output='screen',
        arguments=[
            '/clock@rosgraph_msgs/msg/Clock[ignition.msgs.Clock',
            '/cmd_vel@geometry_msgs/msg/Twist]ignition.msgs.Twist',
            '/odom@nav_msgs/msg/Odometry[ignition.msgs.Odometry',
            '/tf@tf2_msgs/msg/TFMessage[ignition.msgs.Pose_V',
            '/joint_states@sensor_msgs/msg/JointState[ignition.msgs.Model',
            '/scan@sensor_msgs/msg/LaserScan[ignition.msgs.LaserScan',
            '/camera/image_raw@sensor_msgs/msg/Image[ignition.msgs.Image',
        ],
        parameters=[{'use_sim_time': True}])

    return LaunchDescription(args + [gz_gui, gz_headless, rsp, bridge, spawn])