"""One private, pinned TLS channel for a single Y700. No HA API token."""
import asyncio, hashlib, hmac, ipaddress, json, os, re, secrets, ssl, subprocess, time
from pathlib import Path
from aiohttp import web, WSMsgType

DATA = Path("/data")
state = {}
pending = {}
client = None
last = 0
pin = ""
key = ""
lock = asyncio.Lock()

def validate(q):
    if not isinstance(q, dict):
        return False
    op = q.get("op")
    if op in ("status", "restart"):
        return set(q) == {"op"}
    if op == "update":
        return set(q) == {"op", "version"} and isinstance(q["version"],str) and bool(re.fullmatch(r"[0-9]{1,3}(\.[0-9]{1,3}){2}",q["version"]))
    if op != "set" or set(q) != {"op","key","value"}:
        return False
    name, v = q["key"], q["value"]
    if not isinstance(name,str) or not isinstance(v,str):
        return False
    if name == "engine":
        return v in ("google","supertonic")
    if name == "speaker":
        return bool(re.fullmatch("[FM][1-5]",v))
    if not re.fullmatch("-?[0-9]{1,3}",v):
        return False
    return int(v) in {"rate":range(75,126),"pitch":range(85,126),"gain":range(-6,13),"sensitivity":range(101),"fade":(300,500,700)}.get(name,())

async def tablet(request):
    global client, last, state
    if not key or not hmac.compare_digest(request.headers.get("Authorization","").encode(),("Bearer "+key).encode()):
        raise web.HTTPUnauthorized()
    ws = web.WebSocketResponse(heartbeat=20,max_msg_size=4096)
    await ws.prepare(request)
    old,client = client,ws
    if old is not None:
        await old.close()
    try:
        async for msg in ws:
            if msg.type != WSMsgType.TEXT or client is not ws:
                break
            data = json.loads(msg.data)
            if not isinstance(data,dict):
                break
            last = time.monotonic()
            if data.get("result") == "ok":
                state = data
            waiting = pending.get(data.get("id"))
            if waiting and not waiting.done():
                waiting.set_result(data)
    finally:
        if client is ws:
            client = None
    return ws

async def command(q):
    async with lock:
        if client is None or client.closed:
            return {"result":"offline"}
        ident = secrets.token_hex(12)
        future = pending[ident] = asyncio.get_running_loop().create_future()
        try:
            await client.send_json(dict(q,id=ident))
            return await asyncio.wait_for(future, 6)
        except (asyncio.TimeoutError,ConnectionError,RuntimeError):
            return {"result":"timeout"}
        finally:
            pending.pop(ident,None)

def new_key():
    global key
    key = secrets.token_hex(32)
    (DATA/"key.tmp").write_text(key)
    (DATA/"key.tmp").replace(DATA/"key")

async def ui(req):
    global state
    if req.remote != "172.30.32.2":
        raise web.HTTPForbidden()
    headers = {"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"}
    if req.method == "GET":
        return web.Response(text=Path("index.html").read_text(),content_type="text/html",headers=headers)
    if req.headers.get("X-Y700") != "1" or req.content_type != "application/json":
        raise web.HTTPForbidden()
    q = await req.json()
    if q == {"op":"pair"}:
        result = {"pin":pin,"key":key}
    elif q == {"op":"revoke"}:
        new_key()
        if client is not None:
            await client.close()
        state = {}
        result = {"result":"revoked"}
    elif q == {"op":"reconnect"}:
        if client is not None:
            await client.close()
        result = {"result":"reconnecting"}
    elif validate(q):
        result = await command(q)
    else:
        raise web.HTTPBadRequest()
    return web.json_response(result,headers=headers)

async def main():
    global key, pin
    os.umask(0o077)
    if not (DATA/"key").exists():
        new_key()
    key = (DATA/"key").read_text()
    assert re.fullmatch("[a-f0-9]{64}",key)
    cert, private = DATA/"cert.pem", DATA/"tls.key"
    if not cert.exists():
        subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1825",
                        "-subj","/CN=Y700 Manager","-keyout",str(private),"-out",str(cert)],check=True,stderr=subprocess.DEVNULL)
    pin = hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert.read_text())).hexdigest()
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain(cert,private)
    admin = web.Application(client_max_size=2048)
    admin.router.add_get("/",ui)
    admin.router.add_post("/command",ui)
    api = web.Application()
    api.router.add_get("/manager",tablet)
    for app,port,ctx in [(admin,18764,None),(api,18765,tls)]:
        runner = web.AppRunner(app,access_log=None)
        await runner.setup()
        await web.TCPSite(runner,"0.0.0.0",port,ssl_context=ctx).start()
    await asyncio.Event().wait()

if __name__ == "__main__":
    asyncio.run(main())
