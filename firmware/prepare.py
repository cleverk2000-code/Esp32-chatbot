"""Generate private credentials in the checkout, never in the public repository."""
import base64
import getpass
import json
import os
import secrets
from pathlib import Path

dest = Path(__file__).with_name('secrets.yaml')
ssid = input('Wi-Fi SSID > ').strip()
password = getpass.getpass('Wi-Fi password > ')
if not ssid or not password:
    raise SystemExit('Wi-Fi settings required')
data = dict(wifi_ssid=ssid, wifi_password=password,
            api_key=base64.b64encode(secrets.token_bytes(32)).decode(),
            ota_password=secrets.token_urlsafe(24))
with os.fdopen(os.open(dest,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w') as f:
    for k,v in data.items():
        print(k,json.dumps(v,ensure_ascii=False),sep=': ',file=f)
print('HA API key is in',dest)
print('Pairing token for HA and Y700 (save privately)',secrets.token_hex(32))
