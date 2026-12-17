#!/usr/bin/env python3
"""
Place an order:  ros2 run brew_bot order.py 3     (or: 3,5 | table_4 | t2 | home)
"""
import sys
import time
import rclpy
from std_msgs.msg import String

def main():
    if len(sys.argv) < 2:
        print('usage: ros2 run brew_bot order.py <table number | "3,5" | home>')
        return 1
    rclpy.init()
    node = rclpy.create_node('cafe_order_client')
    pub = node.create_publisher(String, '/cafe/order', 10)

    deadline = time.time() + 5.0
    while pub.get_subscription_count() == 0 and time.time() < deadline:
        rclpy.spin_once(node, timeout_sec=0.1)
    if pub.get_subscription_count() == 0:
        print('No waiter node is listening on /cafe/order (is cafe.launch.py running?)')
        node.destroy_node()
        rclpy.shutdown()
        return 1

    pub.publish(String(data=' '.join(sys.argv[1:])))
    rclpy.spin_once(node, timeout_sec=0.2)
    print(f'Order sent: {" ".join(sys.argv[1:])}')
    node.destroy_node()
    rclpy.shutdown()
    return 0

if __name__ == '__main__':
    sys.exit(main())