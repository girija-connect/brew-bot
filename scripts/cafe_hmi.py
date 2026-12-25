#!/usr/bin/env python3
"""
Web HMI for Brew Bot. It takes orders and drives Nav2 itself, runs without the waiter node:
    ros2 launch brew_bot hmi.launch.py
Table QR: /?table=3&key=...   Robot tablet: /bot?key=...   Hidden owner page: /owner
The owner page lists every link and QR code. Only private (café LAN) addresses are served.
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
# Menu card: section -> item -> (price in rupees, ingredients, types, full details)
MENU = {
    'Steam & Soul': {
        'Cappuccino': ('', 150, 'Espresso, steamed milk, thick foam, cocoa', ['hot', 'drink', 'coffee'], '240 ml cup: 30 ml espresso, 120 ml steamed milk, foam, pinch of cocoa'),
        'Saffron chai': ('', 80, 'Milk tea, saffron, cardamom', ['hot', 'drink', 'tea'], '200 ml: 150 ml milk, 1 tsp black tea, 6 saffron strands, cardamom, 2 tsp sugar'),
        'Ginger tea': ('', 60, 'Assam tea, ginger, milk', ['hot', 'drink', 'tea'], '200 ml: 120 ml milk, 1 tsp Assam tea, 5 g fresh ginger, 2 tsp sugar'),
        'Filter coffee': ('', 80, 'Filter coffee decoction, frothy milk', ['hot', 'drink', 'coffee'], '180 ml: 60 ml coffee decoction, 120 ml boiled milk, 2 tsp sugar'),
        'Hot chocolate': ('', 170, 'Dark cocoa, milk, whipped cream', ['hot', 'drink', 'sweet', 'chocolate'], '250 ml: 200 ml milk, 20 g dark cocoa, 2 tsp sugar, whipped cream'),
        'Caramel latte': ('', 190, 'Espresso, milk, caramel sauce', ['hot', 'drink', 'coffee', 'sweet'], '250 ml: 30 ml espresso, 180 ml milk, 20 ml caramel sauce'),
        'Turmeric milk': ('', 130, 'Turmeric, milk, honey, black pepper', ['hot', 'drink', 'sweet'], '200 ml: warm milk, half tsp turmeric, 1 tsp honey, pinch of black pepper'),
        'Hazelnut latte': ('', 190, 'Espresso, hazelnut syrup, milk', ['hot', 'drink', 'coffee'], '250 ml: 30 ml espresso, 180 ml milk, 20 ml hazelnut syrup'),
        'Kashmiri kahwa': ('', 140, 'Green tea, saffron, cinnamon, almonds', ['hot', 'drink', 'tea'], '180 ml: green tea, 4 saffron strands, cinnamon, cardamom, 4 sliced almonds'),
        'Americano': ('', 120, 'Double espresso, hot water', ['hot', 'drink', 'coffee'], '200 ml: 60 ml double espresso, 140 ml hot water, no milk'),
    },
    'Frost Lab': {
        'Iced mocha': ('', 200, 'Espresso, chocolate, milk, ice', ['cold', 'drink', 'coffee', 'chocolate'], '300 ml: 30 ml espresso, 150 ml milk, 20 ml chocolate sauce, ice'),
        'Vanilla cold coffee': ('', 180, 'Cold coffee, vanilla ice cream', ['cold', 'drink', 'coffee', 'sweet'], '300 ml: coffee, 180 ml milk, 1 scoop vanilla ice cream, ice'),
        'Mango shake': ('', 150, 'Mango pulp, milk, ice cream', ['cold', 'drink', 'sweet'], '300 ml: 100 g mango pulp, 150 ml milk, 1 scoop ice cream'),
        'Mint lemonade': ('', 120, 'Lemon, mint, soda, ice', ['cold', 'drink'], '300 ml: 30 ml lemon juice, 8 mint leaves, soda, sugar syrup, ice'),
        'Berry smoothie': ('', 170, 'Strawberry, blueberry, yoghurt', ['cold', 'drink', 'sweet'], '300 ml: 60 g strawberry and blueberry, 120 g yoghurt, honey'),
        'Peach iced tea': ('', 140, 'Black tea, peach, ice', ['cold', 'drink', 'tea'], '300 ml: black tea, 30 ml peach syrup, lemon slice, ice'),
        'Oreo shake': ('', 190, 'Oreo, milk, vanilla ice cream', ['cold', 'drink', 'sweet', 'chocolate'], '300 ml: 4 Oreo biscuits, 180 ml milk, 1 scoop vanilla ice cream'),
        'Coconut pineapple cooler': ('', 160, 'Tender coconut, pineapple, ice', ['cold', 'drink', 'sweet'], '300 ml: 150 ml coconut water, 100 ml pineapple juice, ice'),
        'Rose milk': ('', 130, 'Rose syrup, chilled milk, basil seeds', ['cold', 'drink', 'sweet'], '250 ml: 200 ml chilled milk, 30 ml rose syrup, 1 tsp basil seeds'),
        'Kiwi soda': ('', 150, 'Kiwi, lime, soda', ['cold', 'drink'], '300 ml: 80 g kiwi, 15 ml lime juice, soda, ice'),
    },
    'Munch Studio': {
        'Veg sandwich': ('', 160, 'Brown bread, cucumber, tomato, capsicum, mint chutney', ['savoury', 'snack'], '2 triangles: 3 brown bread slices, cucumber, tomato, capsicum, 20 g mint chutney'),
        'Butter croissant': ('', 120, 'Layered butter pastry', ['savoury', 'snack'], '1 piece (70 g): layered pastry with butter, served warm'),
        'Cheese garlic bread': ('', 140, 'Baguette, mozzarella, garlic butter', ['savoury', 'snack', 'cheesy'], '4 slices: baguette, 50 g mozzarella, 15 g garlic butter, oregano'),
        'Margherita pizza': ('', 260, 'Thin crust, tomato, mozzarella, basil', ['savoury', 'snack', 'cheesy'], '8 inch, 6 slices: 60 g tomato sauce, 90 g mozzarella, fresh basil'),
        'White sauce pasta': ('', 240, 'Penne, cream sauce, cheese, sweet corn', ['savoury', 'snack', 'cheesy'], '300 g bowl: penne, cream sauce, 30 g cheese, sweet corn, capsicum'),
        'French fries': ('', 110, 'Potato fries, sea salt', ['savoury', 'snack'], '150 g: fried potato strips, sea salt, ketchup on the side'),
        'Cheese corn balls': ('', 150, 'Sweet corn, cheese, breadcrumbs', ['savoury', 'snack', 'cheesy'], '6 pieces: sweet corn, 40 g cheese, potato, breadcrumbs, fried'),
        'Mushroom cheese toast': ('', 180, 'Mushroom, onion, cheese, toasted bread', ['savoury', 'snack', 'cheesy'], '2 slices: toasted bread, 60 g mushroom, onion, 40 g cheese'),
        'Cheese nachos': ('', 190, 'Corn chips, cheese sauce, salsa', ['savoury', 'snack', 'cheesy'], '200 g: corn chips, 60 ml cheese sauce, 40 g tomato salsa'),
        'Hummus veg wrap': ('', 170, 'Tortilla, grilled vegetables, hummus', ['savoury', 'snack'], '1 wrap, halved: tortilla, grilled vegetables, 40 g hummus'),
    },
    'Sugar Atelier': {
        'Choco chip muffin': ('', 110, 'Muffin with chocolate chips', ['sweet', 'chocolate'], '1 muffin (90 g): flour, butter, egg, 20 g chocolate chips'),
        'Chocolate cake': ('', 170, 'Chocolate sponge, ganache', ['sweet', 'chocolate'], '1 slice (120 g): chocolate sponge with 30 g ganache'),
        'Choco chunk cookie': ('', 70, 'Butter cookie, chocolate chunks', ['sweet', 'chocolate'], '2 cookies (40 g each): butter dough with chocolate chunks'),
        'Walnut brownie': ('', 210, 'Walnut brownie, vanilla ice cream, chocolate sauce', ['sweet', 'chocolate'], '100 g brownie with walnuts, 1 scoop vanilla ice cream, 20 ml chocolate sauce'),
        'Blueberry cheesecake': ('', 230, 'Cream cheese, biscuit base, blueberry', ['sweet', 'cheesy'], '1 slice (130 g): cream cheese filling, biscuit base, 30 g blueberry topping'),
        'Maple waffle': ('', 180, 'Waffle, maple syrup, fresh cream', ['sweet'], '2 waffles: 30 ml maple syrup, 30 g fresh cream'),
        'Tiramisu': ('', 240, 'Coffee sponge, mascarpone, cocoa', ['sweet', 'coffee'], '100 g cup: coffee soaked sponge, mascarpone cream, cocoa dust'),
        'Gulab jamun rabri': ('', 130, 'Gulab jamun, rabri, pistachio', ['sweet'], '2 gulab jamuns, 60 ml rabri, chopped pistachio'),
        'Cinnamon roll': ('', 140, 'Cinnamon roll, sugar glaze', ['sweet'], '1 roll (110 g): cinnamon, brown sugar, butter, sugar glaze'),
        'Red velvet cake': ('', 190, 'Red velvet sponge, cream cheese frosting', ['sweet'], '1 slice (120 g): red velvet sponge, cream cheese frosting'),
    },
    'Fire Corner': {
        'Paneer Chilli Sandwich': ('', 190, 'Paneer sandwich, green chilli sauce, onion, capsicum', ['spicy', 'savoury', 'snack'], '2 halves: bread, 80 g paneer, 20 g green chilli sauce, onion, capsicum'),
        'Peri peri fries': ('', 130, 'Potato fries, peri peri, spicy mayo', ['spicy', 'savoury', 'snack'], '150 g: potato fries, peri peri seasoning, 30 g spicy mayo'),
        'Chilli garlic toast': ('', 110, 'Bread, chilli garlic butter, coriander', ['spicy', 'savoury', 'snack'], '4 slices: bread, 15 g chilli garlic butter, coriander'),
        'Spicy paneer wrap': ('', 170, 'Tortilla, vegetables, paneer, chipotle sauce', ['spicy', 'savoury'], '1 wrap: tortilla, 70 g paneer, vegetables, 20 g chipotle sauce'),
        'Paneer tikka puff': ('', 120, 'Puff pastry, paneer tikka, onion', ['spicy', 'savoury', 'snack'], '2 puffs: puff pastry, 60 g paneer tikka, onion'),
        'Cheese chilli toast': ('', 150, 'Bread, cheese, green chilli, capsicum', ['spicy', 'savoury', 'cheesy'], '2 slices: bread, 50 g cheese, green chilli, capsicum'),
        'Schezwan noodles': ('', 200, 'Noodles, Schezwan sauce, vegetables', ['spicy', 'savoury'], '300 g bowl: noodles, 40 g Schezwan sauce, cabbage, carrot, capsicum'),
        'Jalapeno poppers': ('', 160, 'Fried cheese bites, jalapeno', ['spicy', 'savoury', 'cheesy', 'snack'], '6 pieces: cheese, chopped jalapeno, breadcrumbs, fried'),
        'Chilli momos': ('', 150, 'Vegetable momos, red chilli chutney', ['spicy', 'savoury', 'snack'], '8 pieces: steamed vegetable momos, 40 g red chilli chutney'),
        'Arrabbiata pasta': ('', 240, 'Penne, tomato, red chilli, garlic', ['spicy', 'savoury'], '300 g bowl: penne, tomato sauce, red chilli flakes, garlic, olive oil'),
    },
}
ITEMS = {name: item for group in MENU.values() for name, item in group.items()}
ACTIVE = ('kitchen', 'load', 'delivering', 'serving')

KEYFILE = os.path.expanduser('~/.brew_bot_secret')
if not os.path.exists(KEYFILE):
    with open(KEYFILE, 'w') as f:
        f.write(secrets.token_hex(16))
with open(KEYFILE) as f:
    SECRET = f.read().encode()


def key(name):   # code for each QR link
    return hmac.new(SECRET, str(name).encode(), hashlib.sha256).hexdigest()[:10]


fails = {}  
lock = threading.Lock()
orders, current, status = [], None, 'Robot is getting ready, one moment'
paused = threading.Event()
calls, soldout = [], set()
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


def new_order(table, items, note=''):
    total = sum(ITEMS[k][1] * q for k, q in items.items())   # price at the time of ordering
    orders.append({'id': len(orders) + 1, 'table': table, 'items': items, 'total': total, 'note': note,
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
    update(text='Robot is delayed, our staff will help you')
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
    update('kitchen', f'Robot is collecting the order for table {table}')
    if not (go(nav, places['kitchen'], 'kitchen') and wait_for_button('load', 'Your order is being prepared')):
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
            current = None if away or go_home.is_set() or paused.is_set() else next(
                (o for o in orders if o['stage'] == 'queued'), None)
        if current:
            deliver(nav, places)
            away = True
        elif away or go_home.is_set():
            update(text='Robot is heading back')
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
    return {'status': status, 'menu': MENU, 'mine': mine, 'current': current, 'trip': round(trip),
            'soldout': list(soldout), 'paused': paused.is_set()}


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
        if self.path in ('/admin', '/home', '/pause', '/clear', '/soldout') or (self.path == '/cancel' and 'pin' in data):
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
                return self.reply({'orders': orders, 'status': status, 'links': links, 'calls': calls})
        out = {}
        with lock:
            if self.path == '/order':
                table = int(data['table'])
                items = {k: int(v) for k, v in data['items'].items() if k in ITEMS and k not in soldout and int(v) > 0}
                if not 1 <= table <= 7 or not items:
                    return self.reply({'error': 'Pick a table and at least one item.'}, 400)
                new = new_order(table, items, str(data.get('note', '')).strip()[:120])['id']
                out = {'id': new, 'token': key(f'order{new}')}
            elif self.path == '/cancel':
                order = next((o for o in orders if o['id'] == data.get('id')), None)
                if not order or order['stage'] != 'queued':
                    return self.reply({'error': 'Only waiting orders can be cancelled.'}, 409)
                if data.get('pin') != PIN and data.get('token') != key(f"order{order['id']}"):
                    return self.reply({'error': 'You cannot cancel this order.'}, 403)
                order['stage'] = 'cancelled'
                save()
            elif self.path == '/call':
                call = {'table': int(data['table']), 'what': data.get('what')}
                if not 1 <= call['table'] <= 7 or call['what'] not in ('Waiter', 'Water', 'Bill'):
                    return self.reply({'error': 'Unknown request.'}, 400)
                if call not in calls:
                    calls.append(call)
            elif self.path == '/clear':
                if 0 <= data.get('i', -1) < len(calls):
                    calls.pop(data['i'])
            elif self.path == '/soldout':
                if data.get('name') in ITEMS:
                    soldout.add(data['name']) if data.get('off') else soldout.discard(data['name'])
            elif self.path == '/rate':
                order = next((o for o in orders if o['id'] == data.get('id')), None)
                if not order or order['stage'] != 'done' or data.get('token') != key(f"order{order['id']}"):
                    return self.reply({'error': 'You cannot rate this order.'}, 403)
                order['stars'] = max(1, min(5, int(data.get('stars', 5))))
                save()
            elif self.path == '/pause':
                paused.set() if data.get('paused') else paused.clear()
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