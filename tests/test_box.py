import asyncio
import json
import types
import unittest
from unittest.mock import AsyncMock
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from ariya.bridge import Box, Utterance, wav, resample, HELLO, IDLE, THINK, ANSWER, LISTEN, MUSIC

voice = b'\x00\x08\x00\xf8'*960
quiet = bytes(3840)


class BoxTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.box = Box({'threshold':450,'token':'a'*32})
        self.client = AsyncMock()
        self.box.ws = AsyncMock()

    async def tick(self, raw=b'', enabled=True, tap=False, accepted=0):
        data = dict(enabled=enabled, tap=tap, audio=raw.hex(), accepted=accepted)
        self.client.execute_service.return_value = types.SimpleNamespace(
            success=True, response_data=json.dumps(data).encode())
        await self.box.tick(self.client,None)

    def test_silence_and_short_click(self):
        vad = Utterance(450)
        vad.feed(voice[:640])
        for _ in range(80):
            self.assertFalse(vad.feed(quiet))
        self.assertLess(len(vad.data),20000)

    async def test_round_trip(self):
        b = self.box
        await self.tick(voice)
        b.ws.send_bytes.assert_awaited_with(bytes([0])+Box({'threshold':450}).filter_mic(voice))
        await self.tick(tap=True)
        self.assertEqual(b.phase,HELLO)
        b.ws.send_bytes.assert_awaited_with(bytes([1]))
        b.waiting = False
        b.queue.extend(voice)
        await self.tick(accepted=100)
        self.assertEqual(len(b.queue),3740)
        await self.tick(accepted=3740)
        b.done = 1
        await self.tick(voice)
        self.assertEqual(b.phase,LISTEN)
        for _ in range(6):
            await self.tick(quiet)
        self.assertEqual(b.phase,THINK)
        data = b.ws.send_bytes.await_args.args[0]
        self.assertEqual(data[0],2)
        self.assertEqual(len(data),1)
        self.assertTrue(any(call.args[0][0]==3 for call in b.ws.send_bytes.await_args_list))
        await self.tick(enabled=False)
        self.assertEqual(b.phase,IDLE)

    async def test_ws(self):
        b=self.box
        b.ws=None
        b.states['listen']=True
        app=web.Application()
        app.router.add_get('/box',b.tablet)
        async with TestClient(TestServer(app)) as client:
            self.assertEqual((await client.get('/box')).status,403)
            async with client.ws_connect('/box',headers={'Authorization':'Bearer '+'a'*32}) as ws:
                await ws.send_str('wake')
                self.assertEqual(await ws.receive_bytes(timeout=2),bytes([1]))
                await ws.send_bytes(wav(voice))
                await asyncio.sleep(.03)
                self.assertEqual(b.queue,voice)
                b.queue.clear()
                b.phase,b.waiting=THINK,True
                await ws.send_str('{"track":{"id":"42","title":"test","artist":"artist"}}')
                await ws.send_bytes(wav(voice))
                await asyncio.sleep(.03)
                self.assertEqual(b.phase,ANSWER)
                self.assertEqual(b.track,'test · artist')

    async def test_dlna(self):
        self.box.datagram_received(voice,None)
        await self.tick(enabled=False,accepted=3840)
        self.assertEqual(self.client.execute_service.await_args.args[1]['stage'],MUSIC)
        self.assertFalse(self.box.music)
        self.box.ws.send_bytes.assert_not_called()

    async def test_udp(self):
        loop = asyncio.get_running_loop()
        rx,_ = await loop.create_datagram_endpoint(lambda:self.box,local_addr=('127.0.0.1',0))
        tx,_ = await loop.create_datagram_endpoint(asyncio.DatagramProtocol,remote_addr=rx.get_extra_info('sockname'))
        try:
            tx.sendto(voice)
            await asyncio.sleep(.03)
            self.assertEqual(self.box.music,voice)
        finally:
            tx.close()
            rx.close()

    def test_panel(self):
        p=self.box.panel
        p.question='구름은 어떻게 생겨요?'
        layer=p.pixels(LISTEN,1)
        self.assertEqual(len(layer),5760)
        self.assertTrue(any(bytes.fromhex(layer)))
        self.assertEqual(p.pixels(LISTEN,2),'')
        p.answer='물이 수증기로 변해 하늘로 올라가요. 높은 곳의 찬 공기에서 작은 물방울이 돼요. 그 물방울이 많이 모이면 구름이 보여요.'
        p.duration=8
        a=p.pixels(ANSWER,2)
        b=p.pixels(ANSWER,9)
        self.assertTrue(b and a!=b)
        p.lyrics=['이전 줄','현재 줄','다음 줄']
        self.assertEqual(len(p.pixels(MUSIC,10)),5760)
        p.lyrics=[]
        self.assertEqual(p.pixels(MUSIC,12),'-')

    def test_mic(self):
        offset=self.box.filter_mic(b'\xff\x1f'*1920)
        self.assertEqual(offset[-2:],bytes(2))
        clipped=self.box.filter_mic(b'\xff\x7f\x00\x80'*160)
        self.assertEqual(len(clipped),640)

    async def test_stale_pcm_dropped_on_tablet_replacement(self):
        b = self.box
        peer = AsyncMock()
        async def reconnect(*args,**kwargs):
            b.ws = peer
            return types.SimpleNamespace(success=True,response_data=json.dumps(
                dict(enabled=True,audio=voice.hex(),tap=False)).encode())
        self.client.execute_service.side_effect = reconnect
        await b.tick(self.client,None)
        peer.send_bytes.assert_not_called()

    async def test_tablet_write_failure_does_not_reset_esp(self):
        b = self.box
        b.ws.send_bytes.side_effect = ConnectionResetError()
        b.phase = LISTEN
        await self.tick(voice)
        await asyncio.sleep(.01)
        self.assertEqual(b.phase,IDLE)
        b.ws.close.assert_awaited_once()

    async def test_wss_restart(self):
        import tempfile,subprocess,ssl
        from aiohttp import ClientSession
        b = self.box
        b.ws = None
        with tempfile.TemporaryDirectory() as folder:
            crt,key = folder+'/test.crt', folder+'/key.pem'
            subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1',
                            '-subj','/CN=localhost','-addext','subjectAltName=IP:127.0.0.1',
                            '-keyout',key,'-out',crt],check=True,stderr=subprocess.DEVNULL)
            server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            server.load_cert_chain(crt,key)
            client = ssl.create_default_context(cafile=crt)
            async with ClientSession() as session:
                port = 0
                for attempt in range(3):
                    app=web.Application()
                    app.router.add_get('/box',b.tablet)
                    runner=web.AppRunner(app,shutdown_timeout=.1)
                    await runner.setup()
                    try:
                        await web.TCPSite(runner,'127.0.0.1',port,ssl_context=server).start()
                        port=runner.addresses[0][1]
                        ws=await session.ws_connect(f'wss://127.0.0.1:{port}/box',ssl=client,
                            headers={'Authorization':'Bearer '+'a'*32})
                        self.assertEqual(b.phase,IDLE)
                        await self.tick(voice)
                        self.assertEqual((await ws.receive_bytes(timeout=2))[0],0)
                        await self.tick(tap=True)
                        self.assertEqual(await ws.receive_bytes(timeout=2),bytes([1]))
                        if attempt==0:
                            await ws.close()
                        elif attempt==1:
                            b.ws._req.transport.abort()
                            await asyncio.wait_for(ws.receive(),2)
                    finally:
                        await runner.cleanup()
                        await ws.close()
                    self.assertIsNone(b.ws)
                    self.assertEqual(b.phase,IDLE)
