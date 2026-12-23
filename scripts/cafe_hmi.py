#!/usr/bin/env python3
"""
Web HMI for Brew Bot. It takes orders and drives Nav2 itself, so it runs without the waiter node:
    ros2 launch brew_bot hmi.launch.py

Table QR: /?table=3&key=...   Robot tablet: /bot?key=...   Hidden owner page: /owner

The owner page tracks everything. Only private (café LAN) addresses are served.
"""
import hashlib
import hmac
import ipaddress
import json
import math
import os
import re
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import rclpy
import yaml
from ament_index_python.packages import get_package_share_directory
from geometry_msgs.msg import PoseStamped
from nav2_simple_commander.robot_navigator import BasicNavigator, TaskResult

PORT = 8080
PIN = '1234'   # owner PIN, change it
DB = os.path.expanduser('~/.brew_bot_orders.json')
# Menu card: category -> item -> (icon, price in rupees). Edit names and prices here.
MENU = {
    'Hot drinks':   {'Cappuccino': ('☕', 150), 'Masala chai': ('🫖', 60)},
    'Cold drinks':  {'Iced latte': ('🧋', 180)},
    'Snacks':       {'Sandwich': ('🥪', 160), 'Croissant': ('🥐', 120)},
    'Sweet treats': {'Muffin': ('🧁', 110), 'Cake slice': ('🍰', 170), 'Cookie': ('🍪', 70)},
}
ITEMS = {name: item for group in MENU.values() for name, item in group.items()}
ACTIVE = ('kitchen', 'load', 'delivering', 'serving')

KEYFILE = os.path.expanduser('~/.brew_bot_secret')
if not os.path.exists(KEYFILE):
    with open(KEYFILE, 'w') as f:
        f.write(secrets.token_hex(16))
with open(KEYFILE) as f:
    SECRET = f.read().encode()


def key(name):   # secret code inside each QR link
    return hmac.new(SECRET, str(name).encode(), hashlib.sha256).hexdigest()[:10]


fails = {}   # ip -> (wrong PINs, time of the last one)
lock = threading.Lock()
orders, current, status = [], None, 'Waiting for Nav2'
confirmed, go_home = threading.Event(), threading.Event()   # set by the buttons
if os.path.exists(DB):
    with open(DB) as f:
        orders = json.load(f)
    for o in orders:   # unfinished orders from the last run will not be delivered
        if o['stage'] in ACTIVE + ('queued',):
            o['stage'] = 'failed'


def save():
    with open(DB, 'w') as f:
        json.dump(orders, f)


def new_order(table, items):
    total = sum(ITEMS[k][1] * q for k, q in items.items())   # price at the time of ordering
    orders.append({'id': len(orders) + 1, 'table': table, 'items': items, 'total': total,
                   'stage': 'queued', 'placed': time.time()})
    save()
    return orders[-1]


def update(stage=None, text=None):
    """Move the current order to a new stage and set the status line."""
    global current, status
    with lock:
        status = text or status
        if current and stage:
            current['stage'] = stage
            if stage == 'kitchen':
                current['started'] = time.time()
            elif stage == 'serving':
                current['delivered'] = time.time()
            save()
            if stage in ('done', 'failed'):
                current = None


def go(nav, place, label):
    goal = PoseStamped()
    goal.header.frame_id = 'map'
    goal.header.stamp = nav.get_clock().now().to_msg()
    goal.pose.position.x, goal.pose.position.y = float(place['x']), float(place['y'])
    goal.pose.orientation.z = math.sin(place['yaw'] / 2.0)
    goal.pose.orientation.w = math.cos(place['yaw'] / 2.0)
    nav.goToPose(goal)
    while not nav.isTaskComplete():
        if go_home.is_set() and label != 'home':
            nav.cancelTask()
    if nav.getResult() == TaskResult.SUCCEEDED:
        return True
    update(text=f'Could not reach {label}')
    return False


def wait_for_button(stage, text):
    """Wait with no time limit. False if the owner sends the robot home instead."""
    confirmed.clear()
    update(stage, text)
    while rclpy.ok() and not go_home.is_set():
        if confirmed.wait(0.2):
            return True
    return False


def deliver(nav, places):
    table = current['table']
    name = f'table_{table}'
    update('kitchen', f'Heading to the kitchen for table {table}')
    if not (go(nav, places['kitchen'], 'kitchen') and wait_for_button('load', 'Waiting for the tray')):
        return update('failed')
    update('delivering', f'Delivering to table {table}')
    if not go(nav, places['tables'][name], name):
        return update('failed')
    wait_for_button('serving', f'Waiting for pickup at table {table}')
    update('done')


def drive():
    """Main loop: serve queued orders one by one, go home when there is nothing to do."""
    global current
    share = get_package_share_directory('brew_bot')
    with open(os.path.join(share, 'config', 'locations.yaml')) as f:
        places = yaml.safe_load(f)
    nav = BasicNavigator('cafe_hmi')
    home = PoseStamped()
    home.header.frame_id = 'map'
    home.pose.position.x, home.pose.position.y = float(places['home']['x']), float(places['home']['y'])
    home.pose.orientation.z = math.sin(places['home']['yaw'] / 2.0)
    home.pose.orientation.w = math.cos(places['home']['yaw'] / 2.0)
    nav.setInitialPose(home)
    nav.waitUntilNav2Active()
    update(text='Ready for orders')
    away = False
    while rclpy.ok():
        with lock:
            current = None if away or go_home.is_set() else next(
                (o for o in orders if o['stage'] == 'queued'), None)
        if current:
            deliver(nav, places)
            away = True
        elif away or go_home.is_set():
            update(text='Returning home')
            go(nav, places['home'], 'home')
            go_home.clear()
            away = False
            update(text='Ready for orders')
        else:
            time.sleep(0.2)


def public(ids):
    """What customers and the robot screen may see: their own orders and the current one."""
    trips = [o['delivered'] - o['started'] for o in orders if 'delivered' in o][-10:]
    trip = sum(trips) / len(trips) if trips else 90
    mine, ahead = [], 0
    for o in orders:
        if o['stage'] in ACTIVE + ('queued',):
            ahead += 1
        if o['id'] in ids:
            eta = ahead * trip - (time.time() - o.get('started', time.time()))
            mine.append({**o, 'eta': max(10, round(eta))})
    return {'status': status, 'menu': MENU, 'mine': mine, 'current': current, 'trip': round(trip)}


class Handler(BaseHTTPRequestHandler):
    def parse_request(self):
        ok = super().parse_request()
        if ok and not ipaddress.ip_address(self.client_address[0]).is_private:
            self.send_error(403)
            return False
        return ok

    def reply(self, data, code=200, ctype='application/json'):
        body = data if isinstance(data, str) else json.dumps(data)
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.end_headers()
        self.wfile.write(body.encode())

    def do_GET(self):
        path, _, query = self.path.partition('?')
        if path == '/state':
            with lock:
                return self.reply(public([int(i) for i in re.findall(r'\d+', query)]))
        share = get_package_share_directory('brew_bot')
        with open(os.path.join(share, 'web', 'index.html'), encoding='utf-8') as f:
            self.reply(f.read(), ctype='text/html; charset=utf-8')

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        ip, code = self.client_address[0], data.get('key')
        staff = code == key('bot')
        if self.path in ('/admin', '/home'):
            count, last = fails.get(ip, (0, 0))
            if count >= 5 and time.time() - last < 60:
                return self.reply({'error': 'Too many tries. Wait a minute.'}, 429)
            if data.get('pin') != PIN:
                fails[ip] = (count + 1, time.time())
                return self.reply({'error': 'Wrong PIN.'}, 403)
            fails.pop(ip, None)
        if self.path == '/admin':
            links = {f'Table {n}': f'/?table={n}&key={key(n)}' for n in range(1, 8)}
            links['Robot tablet'] = f"/bot?key={key('bot')}"
            with lock:
                return self.reply({'orders': orders, 'status': status, 'links': links})
        out = {}
        with lock:
            if self.path == '/order':
                table = int(data['table'])
                items = {k: int(v) for k, v in data['items'].items() if k in ITEMS and int(v) > 0}
                if not 1 <= table <= 7 or not items:
                    return self.reply({'error': 'Pick a table and at least one item.'}, 400)
                out = {'id': new_order(table, items)['id']}
            elif self.path == '/done':
                if not current or current['id'] != data.get('id'):
                    return self.reply({'error': 'The robot is not waiting for this order.'}, 409)
                owner = data.get('pin') == PIN
                allowed = current['stage'] == 'serving'
                if not (staff or owner or allowed):
                    return self.reply({'error': 'Only staff or this table can do that.'}, 403)
                if current['stage'] == 'serving':
                    current['picked'] = time.time()
                    save()
                confirmed.set()
            elif self.path == '/home':
                go_home.set()
            else:
                return self.reply({'error': 'Unknown request.'}, 404)
        self.reply(out)

    def log_message(self, *args):
        pass


def main():
    rclpy.init()
    server = ThreadingHTTPServer(('0.0.0.0', PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f'Cafe HMI on http://localhost:{PORT}', flush=True)
    try:
        drive()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()


if __name__ == '__main__':
    main()