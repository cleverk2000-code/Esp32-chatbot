"""One speaker, one paired tablet. PCM never touches disk on the HA host."""
import asyncio
import audioop
import hmac
import io
import json
import ssl
import time
import wave
from pathlib import Path

from .display import Panel
import aioesphomeapi as esp
from aiohttp import web, WSMsgType

IDLE, HELLO, LISTEN, THINK, ANSWER, LOST, MUTED, MUSIC = range(8)


def wav(raw):
    out = io.BytesIO()
    with wave.open(out, 'wb') as w:
        w.setparams((1, 2, 16000, 0, 'NONE', ''))
        w.writeframes(raw)
    return out.getvalue()


def resample(data):
    with wave.open(io.BytesIO(data)) as w:
        rate, channels = w.getframerate(), w.getnchannels()
        if w.getsampwidth() != 2 or channels not in (1, 2) or not 8000 <= rate <= 96000:
            raise ValueError("PCM16 required")
        pcm = w.readframes(40 * rate)
        if channels == 2:
            pcm = audioop.tomono(pcm, 2, .5, .5)
        if not pcm:
            raise ValueError("empty audio")
        return audioop.ratecv(pcm, 2, 1, rate, 16000, None)[0]


class Utterance:
    def __init__(self, threshold, silence_ms=1150, max_ms=15000, floor=None):
        self.threshold = max(50, int(threshold))
        self.silence_bytes = max(16000, int(silence_ms * 32))
        self.max_bytes = max(64000, int(max_ms * 32))
        self.floor = float(floor) if floor is not None else min(120.0, self.threshold * 0.35)
        self.data = bytearray()
        self.voiced = self.silence = 0

    def gate(self):
        # Adapt down for quiet child voices in quiet rooms and rise above steady noise.
        if self.floor * 2.2 < self.threshold:
            return max(140.0, self.floor * 2.2)
        return min(max(self.threshold * 1.8, 1200.0), max(float(self.threshold), self.floor * 1.45))

    def feed(self, data):
        self.data.extend(data)
        rms = audioop.rms(data, 2)
        if rms >= self.gate():
            self.voiced += len(data)
            self.silence = 0
        else:
            self.silence += len(data)
            if rms < self.threshold or self.voiced == 0:
                rate = 0.15 if rms < self.floor else 0.04
                self.floor = max(25.0, min(self.threshold * 1.4, self.floor + (rms - self.floor) * rate))
        if self.voiced < 3840 and self.silence > 16000:
            self.voiced = 0
            del self.data[:-9600]
        return self.voiced >= 3840 and (self.silence >= self.silence_bytes or len(self.data) >= self.max_bytes)


class Box(asyncio.DatagramProtocol):
    def __init__(self, opts):
        self.panel = Panel()
        self.opts = opts
        self.gain = 10**(opts.get("mic_gain_db",3)/20)
        self.prev_x = self.prev_y = 0
        self.ambient_floor = min(120.0, max(50, int(opts.get('threshold', 450))) * 0.35)
        self.music_until = 0
        self.ws = self.device = None
        self.states = {}
        self.keys = {}
        self.music = bytearray()
        self.track = ''
        self.dlna = False
        self.reset()

    def _utterance(self):
        return Utterance(
            self.opts.get('threshold', 450),
            silence_ms=self.opts.get('silence_ms', 1150),
            floor=self.ambient_floor,
        )

    def _observe_ambient(self, data):
        rms = audioop.rms(data, 2)
        limit = max(self.opts.get('threshold', 450) * 1.5, self.ambient_floor * 2.5, 220.0)
        if rms <= limit:
            rate = 0.15 if rms < self.ambient_floor else 0.02
            self.ambient_floor = max(25.0, min(1200.0, self.ambient_floor + (rms - self.ambient_floor) * rate))

    def filter_mic(self, data):
        # DC rejection / ~85 Hz high-pass, bounded gain, no tablet stereo assumptions.
        from array import array
        samples = array('h',data)
        x,y = self.prev_x,self.prev_y
        for i,v in enumerate(samples):
            y = .967*(y+v-x)
            x = v
            samples[i] = min(32767,max(-32768,round(y*self.gain)))
        self.prev_x,self.prev_y = x,y
        return samples.tobytes()

    def reset(self):
        self.panel.clear()
        self.prev_x = self.prev_y = 0
        self.phase = IDLE
        self.queue = bytearray()
        self.voice = self._utterance()
        self.deadline = self.done = 0
        self.waiting = False
        self.music.clear()

    def listen_seamless(self):
        # Keep HPF state intact across IDLE -> LISTEN so continuous speech has zero click.
        self.panel.clear()
        self.phase = LISTEN
        self.queue = bytearray()
        self.voice = self._utterance()
        self.deadline = time.monotonic() + 16
        self.done = 0
        self.waiting = False
        self.music.clear()

    def set_volume(self, value):
        if not self.device or esp.NumberInfo not in self.keys:
            return None
        current = int(self.states.get('volume', 32))
        if isinstance(value, str):
            low = value.strip().lower()
            if low == 'up':
                target = min(85, current + 10)
            elif low == 'down':
                target = max(5, current - 10)
            else:
                try:
                    target = max(0, min(85, int(low)))
                except ValueError:
                    return None
        elif isinstance(value, (int, float)):
            target = max(0, min(85, int(round(value))))
        else:
            return None
        self.device.number_command(self.keys[esp.NumberInfo], target)
        self.states['volume'] = target
        return target

    def datagram_received(self, data, addr):
        if self.phase == IDLE and len(data) % 2 == 0:
            self.music_until = time.monotonic()+.45
            self.music.extend(data)
            del self.music[:-16000]

    async def tablet(self, req):
        key = self.opts['token']
        if len(key) < 32 or not hmac.compare_digest(req.headers.get('Authorization','').encode(),
                                                    ('Bearer '+key).encode()):
            raise web.HTTPForbidden()
        if self.ws is not None:
            raise web.HTTPConflict()
        ws = web.WebSocketResponse(heartbeat=6, max_msg_size=8000000)
        if getattr(self, "_pairing", False):
            raise web.HTTPConflict()
        self._pairing = True
        try:
            await ws.prepare(req)
        finally:
            self._pairing = False
        self.ws = ws
        try:
            async for msg in ws:
                if msg.type == WSMsgType.TEXT:
                    if msg.data == 'wake' and self.phase == IDLE and self.states.get('listen'):
                        await self.greet()
                    elif msg.data == 'wake_seamless' and self.phase == IDLE and self.states.get('listen'):
                        self.listen_seamless()
                    elif msg.data == 'error':
                        self.reset()
                    elif msg.data.startswith('{'):
                        event = json.loads(msg.data)
                        if 'lyrics' in event:
                            self.panel.lyrics = [str(line)[:140] for line in event['lyrics'][:3]]
                            continue
                        if 'volume' in event:
                            self.set_volume(event['volume'])
                        stage = event.get('stage')
                        if stage == 'think' and self.phase == LISTEN:
                            self.phase, self.waiting = THINK, True
                            self.deadline = time.monotonic() + 45
                        elif stage == 'idle' and self.phase in (HELLO, LISTEN, THINK):
                            self.reset()
                            continue
                        if 'partial' in event and self.phase==LISTEN:
                            self.panel.question = str(event['partial'])[:300]
                        if 'question' in event and self.phase in (LISTEN, THINK):
                            self.panel.question = str(event['question'])[:300]
                        if 'answer' in event and self.phase in (LISTEN, THINK):
                            self.panel.answer = str(event['answer'])[:500]
                        if 'track' not in event:
                            continue
                        hit = event.get('track') or {}
                        self.track = ' · '.join(str(hit.get(k,''))[:90] for k in ('title','artist')) if hit else ''
                elif msg.type == WSMsgType.BINARY and self.waiting:
                    self.queue = bytearray(resample(msg.data))
                    self.panel.duration = len(self.queue)/32000
                    self.waiting = False
                    if self.phase == THINK:
                        self.phase = ANSWER
                    self.deadline = time.monotonic() + 50
        finally:
            self.ws = None
            self.panel.lyrics = []
            self.reset()
        return ws

    async def send_tablet(self, packet):
        # A slow or missing tablet must not tear down ESPHome or replay old PCM.
        peer = self.ws
        if peer is None:
            return False
        try:
            await asyncio.wait_for(peer.send_bytes(packet), timeout=.4)
            return self.ws is peer
        except (TimeoutError, ConnectionError, RuntimeError):
            if self.ws is peer:
                self.reset()
                asyncio.create_task(peer.close())
            return False

    async def greet(self):
        self.reset()
        self.phase, self.waiting = HELLO, True
        self.deadline = time.monotonic()+18
        await self.send_tablet(bytes([1]))

    async def tick(self, client, service):
        now = time.monotonic()
        if self.deadline and now > self.deadline:
            if self.phase==LISTEN and self.ws:
                await self.send_tablet(bytes([4]))
            if self.waiting and self.ws:
                await self.ws.close()
            self.reset()
        if self.done and now >= self.done:
            finished = self.phase
            self.reset()
            if finished == HELLO:
                self.phase, self.deadline = LISTEN, now+14
        phase = self.phase
        if phase == IDLE:
            phase = MUSIC if self.music or now<self.music_until else IDLE if self.ws else LOST
        buf = self.music if phase == MUSIC else self.queue
        chunk = bytes(buf[:3840])
        peer = self.ws
        result = await client.execute_service(service, {'stage': phase, 'pcm': chunk.hex(), 'pixels': self.panel.pixels(phase,now)},
                                              return_response=True, timeout=2)
        if not result or not result.success:
            raise ConnectionError()
        data = json.loads(result.response_data)
        self.states["fps"] = data.get("fps10",0)/10
        if "dropped" in data:
            self.states["dropped"] = int(data["dropped"])
        if peer is not self.ws or (self.phase != phase and phase not in (LOST, MUSIC)):
            return
        if not data['enabled'] and phase != MUSIC:
            if self.phase != IDLE:
                if self.ws and self.phase==LISTEN:
                    await self.send_tablet(bytes([4]))
                self.reset()
            return
        if data['tap'] and self.ws and self.phase == IDLE:
            await self.greet()
            return
        if chunk:
            del buf[:data.get('accepted',0)]
            if phase != MUSIC and not buf:
                self.done = time.monotonic()+.62
        raw = bytes.fromhex(data.get('audio',''))
        if not raw or not self.ws:
            return
        raw = self.filter_mic(raw)
        if phase == IDLE:
            self._observe_ambient(raw)
            await self.send_tablet(bytes([0])+raw)
        elif phase == LISTEN:
            if not await self.send_tablet(bytes([3])+raw):
                return
            if not self.voice.feed(raw):
                return
            self.phase, self.waiting = THINK, True
            self.deadline = time.monotonic()+45
            await self.send_tablet(bytes([2]))

    def update(self, state):
        if isinstance(state, esp.SwitchState):
            self.states['listen'] = state.state
        elif isinstance(state, esp.LightState):
            self.states['screen'] = round(100*state.brightness) if state.state else 0
        elif isinstance(state, esp.NumberState):
            self.states['volume'] = round(state.state)

    async def connect(self):
        while True:
            client = esp.APIClient(self.opts['device'], 6053, noise_psk=self.opts['api_key'])
            try:
                await client.connect(login=True)
                entities, services = await client.list_entities_services()
                service = next(s for s in services if s.name == 'exchange')
                self.keys = {type(e):e.key for e in entities}
                client.subscribe_states(self.update)
                self.device = client
                while True:
                    start = time.monotonic()
                    await self.tick(client,service)
                    await asyncio.sleep(max(.002, .06-(time.monotonic()-start)))
            except Exception as e:
                print('ESPHome reconnect:', type(e).__name__)
            finally:
                self.device = None
                self.states.clear()
                self.reset()
                await client.disconnect()
            await asyncio.sleep(4)

    async def ui(self, req):
        if req.remote not in ('172.30.32.2','127.0.0.1','::1'):
            raise web.HTTPForbidden()
        if req.path == '/':
            return web.FileResponse(Path(__file__).with_name('index.html'))
        if req.method == 'POST':
            if not self.device or req.headers.get('X-Box') != '1':
                raise web.HTTPConflict()
            cmd = await req.json()
            n = max(0,min(100,int(cmd['value'])))
            if cmd['key']=='volume':
                self.device.number_command(self.keys[esp.NumberInfo],min(n,85))
            elif cmd['key']=='listen':
                self.device.switch_command(self.keys[esp.SwitchInfo],bool(n))
            elif cmd['key']=='screen':
                self.device.light_command(self.keys[esp.LightInfo],bool(n),brightness=n/100)
            elif cmd['key']=='talk':
                self.device.button_command(self.keys[esp.ButtonInfo])
        return web.json_response(dict(self.states, box=self.device is not None, tablet=self.ws is not None,
                                      dlna=self.dlna, phase=MUSIC if self.music else self.phase, track=self.track))


async def renderer(box):
    loop = asyncio.get_running_loop()
    transport,_ = await loop.create_datagram_endpoint(lambda:box,local_addr=('127.0.0.1',18767))
    try:
        proc = await asyncio.create_subprocess_exec('gmediarender','-f','Ariya BOX','-I',box.opts['interface'],
            '--gstout-videosink=fakesink',
            '--gstout-audiopipe=audioconvert ! audioresample ! audio/x-raw,format=S16LE,rate=16000,channels=1 ! udpsink host=127.0.0.1 port=18767 sync=true',
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
        box.dlna = True
        try:
            await proc.wait()
        finally:
            if proc.returncode is None:
                proc.terminate()
                await proc.wait()
    finally:
        box.dlna = False
        transport.close()


async def main():
    opts = json.loads(Path('/data/options.json').read_text())
    box = Box(opts)
    admin, api = web.Application(), web.Application()
    admin.router.add_get('/',box.ui)
    admin.router.add_get('/state',box.ui)
    admin.router.add_post('/state',box.ui)
    api.router.add_get('/box',box.tablet)
    for app,port in [(admin,8764),(api,8765)]:
        tls = None
        if app is api:
            tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            try:
                tls.load_cert_chain('/ssl/'+Path(opts['cert']).name,'/ssl/'+Path(opts['key']).name)
            except (OSError,ssl.SSLError):
                print('Tablet disabled: check TLS certificate and key')
                continue
        runner = web.AppRunner(app,access_log=None)
        await runner.setup()
        await web.TCPSite(runner,'0.0.0.0',port,ssl_context=tls).start()
    tasks = [box.connect()]
    if opts['dlna']:
        tasks.append(renderer(box))
    await asyncio.gather(*tasks)


if __name__ == '__main__':
    asyncio.run(main())
