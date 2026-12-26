#!/usr/bin/env python3
"""
Make the table QR codes QR_1.png ... QR_7.png in this folder.
    python3 make_qr.py          (finds this computer's address itself)
    python3 make_qr.py <IP>     (to choose the address)
Running it again replaces the images.
"""
import os
import socket
import sys

import qrcode

PORT = 8080
HERE = os.path.dirname(os.path.realpath(__file__))


def my_ip():   # the address used on the local network; no data is sent
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(('10.255.255.255', 1))
        except OSError:
            sys.exit('No network found. Connect to Wi-Fi or run: python3 make_qr.py <IP>')
        return s.getsockname()[0]


ip = sys.argv[1] if len(sys.argv) > 1 else my_ip()
print(f'Address used: http://{ip}:{PORT}')
for n in range(1, 8):
    qrcode.make(f'http://{ip}:{PORT}/?table={n}&key=t').save(os.path.join(HERE, f'QR_{n}.png'))
    print(f'QR_{n}.png')
