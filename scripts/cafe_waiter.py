#!/usr/bin/env python3
"""
Listens for orders on /cafe/order and delivers them with Nav2. Status is published on /cafe/status.

order "3"  -->  kitchen (wait for tray load) --> table_3 (wait for pickup) --> home

Accepted order strings:  "3"  "table_3"  "t3"  "3,5"  "home"
"""
import math
import os
import re
import time
from collections import deque

import rclpy
import yaml
from ament_index_python.packages import get_package_share_directory
from geometry_msgs.msg import PoseStamped
from nav2_simple_commander.robot_navigator import BasicNavigator, TaskResult
from std_msgs.msg import String

class CafeWaiter(BasicNavigator):
    def __init__(self):
        super().__init__()
        self.declare_parameter('kitchen_wait', 15.0)   # seconds to "load the tray"
        self.declare_parameter('table_wait', 15.0)     # seconds for guest to take the food
        self.kitchen_wait = self.get_parameter('kitchen_wait').value
        self.table_wait = self.get_parameter('table_wait').value

        share = get_package_share_directory('brew_bot')
        with open(os.path.join(share, 'config', 'locations.yaml')) as f:
            self.loc = yaml.safe_load(f)

        self.queue = deque()
        self.create_subscription(String, '/cafe/order', self.on_order, 10)
        self.status_pub = self.create_publisher(String, '/cafe/status', 10)

    # ------------------------------------------------------------ helpers 
    def say(self, text):
        self.get_logger().info(text)
        self.status_pub.publish(String(data=text))

    def pose(self, p):
        msg = PoseStamped()
        msg.header.frame_id = 'map'
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.pose.position.x = float(p['x'])
        msg.pose.position.y = float(p['y'])
        msg.pose.orientation.z = math.sin(p['yaw'] / 2.0)
        msg.pose.orientation.w = math.cos(p['yaw'] / 2.0)
        return msg

    def pause(self, seconds):
        end = time.time() + seconds
        while time.time() < end and rclpy.ok():
            rclpy.spin_once(self, timeout_sec=0.1)

    def go(self, p, label):
        self.goToPose(self.pose(p))
        last = 0.0
        while not self.isTaskComplete():
            rclpy.spin_once(self, timeout_sec=0.1)
            fb = self.getFeedback()
            if fb and time.time() - last > 3.0:
                last = time.time()
                self.get_logger().info(
                    f'-> {label}: {fb.distance_remaining:.1f} m to go')
        result = self.getResult()
        if result != TaskResult.SUCCEEDED:
            self.say(f'Could not reach {label} ({result.name})')
            return False
        return True

    # -------------------------------------------------------------- orders 
    def on_order(self, msg):
        text = msg.data.strip().lower()
        if 'home' in text:
            self.queue.append('home')
            return
        nums = re.findall(r'\d+', text)
        if not nums:
            self.say(f'Ignoring unknown order "{msg.data}"')
            return
        for n in nums:
            self.queue.append(f'table_{int(n)}')
        self.say(f'Order(s) queued: {", ".join(f"table_{int(n)}" for n in nums)}')

    def deliver(self, key):
        if key == 'home':
            self.say('Going home')
            self.go(self.loc['home'], 'home')
            return
        if key not in self.loc['tables']:
            self.say(f'{key} does not exist in this cafe')
            return

        self.say(f'Heading to the kitchen for {key}')
        if not self.go(self.loc['kitchen'], 'kitchen'):
            self.go(self.loc['home'], 'home')
            return
        self.say(f'At the kitchen - load the tray ({self.kitchen_wait:.0f}s)')
        self.pause(self.kitchen_wait)

        self.say(f'Delivering to {key}')
        if self.go(self.loc['tables'][key], key):
            self.say(f'Enjoy your meal at {key}! Waiting {self.table_wait:.0f}s for pickup')
            self.pause(self.table_wait)
        self.say('Returning home')
        self.go(self.loc['home'], 'home')
        self.say('Ready for the next order')

    def run(self):
        self.setInitialPose(self.pose(self.loc['home']))
        self.say('Waiting for Nav2 to become active...')
        self.waitUntilNav2Active()
        self.say('Nav2 active. Send an order, e.g. ros2 run brew_bot order.py 3')
        while rclpy.ok():
            rclpy.spin_once(self, timeout_sec=0.2)
            if self.queue:
                self.deliver(self.queue.popleft())

def main():
    rclpy.init()
    waiter = CafeWaiter()
    try:
        waiter.run()
    except KeyboardInterrupt:
        pass
    finally:
        waiter.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()

if __name__ == '__main__':
    main()