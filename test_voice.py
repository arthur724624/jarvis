"""Run in the optional voice venv. Uses generated audio only, no device I/O."""
import unittest
import importlib.util
from unittest.mock import Mock,patch


@unittest.skipUnless(importlib.util.find_spec('livekit') and importlib.util.find_spec('sherpa_onnx'),'voice environment required')
class VoiceTest(unittest.TestCase):
    def test_room_and_interrupt(self):
        import duplex,numpy as np
        guard=duplex.RoomGate()
        noise=np.full(1280,45,dtype=np.int16)
        for _ in range(24):
            guard.observe(noise)
        voice=noise*4
        self.assertFalse(guard.speech(.41,noise,False))
        self.assertTrue(guard.speech(.41,voice,False))
        self.assertFalse(guard.speech(.41,voice,True))
        self.assertFalse(guard.interrupt(.98,voice))
        self.assertTrue(guard.interrupt(.98,voice))
        self.assertFalse(guard.interrupt(.0,noise))
        for _ in range(4):
            self.assertFalse(guard.interrupt(.92,noise))
        self.assertGreater(duplex.end_pause('check this and'),.9)
        self.assertLess(duplex.end_pause('完成了。'),.48)
        self.assertEqual(duplex.end_pause('Thailand'),.48)

    def test_interrupt_flush(self):
        import duplex
        with patch.object(duplex.threading,'Thread'):
            player=duplex.Player()
        import time
        samples=[]
        player.speak('验证码 123456')
        self.assertTrue(player.events.empty())
        for _ in range(30):
            player.speak('please stop.')
            start=time.monotonic_ns()
            player.clear()
            samples.append((time.monotonic_ns()-start)/1e6)
            self.assertTrue(player.events.empty())
            self.assertFalse(player.busy())
        print('queue clear n=30 p50/p95 ms',sorted(samples)[14],sorted(samples)[28])
        self.assertLessEqual(sorted(samples)[28],150)
        player.speak('https://example.org/abc')
        self.assertTrue(player.events.empty())

    def test_render_queue(self):
        import duplex,numpy as np
        with patch.object(duplex.threading,'Thread'):
            player=duplex.Player()
        player.speak('First!Second?')
        self.assertEqual(player.pending,2)
        player.samples.append(np.array([5,6],dtype=np.int16))
        block=np.ones((160,1),dtype=np.int16)
        player.play(block)
        self.assertEqual(list(block[:3,0]),[5,6,0])
        player.clear()
        player.play(block)
        self.assertFalse(block.any())
        self.assertFalse(player.busy())
        self.assertEqual([duplex.window(s) for s in ('确认','需要吗？','收到')],[16,20,12])
        with patch.object(duplex.sd,'default',Mock(device=[1,2])) as defaults:
            route=duplex.audio_route()
            defaults.device=[3,2]
            self.assertNotEqual(route,duplex.audio_route())

    def test_clear_and_language(self):
        from unittest.mock import Mock,patch
        import duplex,local_speech,voice_worker
        with patch.object(duplex.threading,'Thread'):
            player=duplex.Player()
            player.speak('Stop now.')
            player.samples.append([10])
            generation=player.generation
            player.clear()
            self.assertFalse(player.busy())
            self.assertGreater(player.generation,generation)
        self.assertTrue(duplex.friday_call('Hey, Friday!'))
        self.assertFalse(duplex.friday_call('Friday next week'))
        model=Mock()
        model.transcribe.return_value=([Mock(text='omit',no_speech_prob=.8),Mock(text='hello',no_speech_prob=.1)],None)
        self.assertEqual(local_speech.transcribe(model,[],True,'en'),'hello')
        self.assertFalse(model.transcribe.call_args.kwargs['multilingual'])
        self.assertFalse(model.transcribe.call_args.kwargs['vad_filter'])
        with patch('builtins.print') as out:
            voice_worker.emit(cancel=True,serial=8)
            self.assertIn('"serial": 8',out.call_args.args[0])

    def test_audio(self):
        import voice_worker
        import duplex
        import numpy as np
        wake,stt,vad,speaker=voice_worker.models()
        signal=duplex.synth(speaker,'Hey Jarvis. Check my computer performance. Please tell me about memory usage.')
        clean=signal.astype('float32')/32768
        quiet=(signal.astype('float32')*.08).astype('int16')
        raised=np.concatenate([voice_worker.lift(quiet[i:i+1280]) for i in range(0,len(quiet),1280)])
        self.assertGreater(np.std(raised),np.std(quiet)*1.5)
        self.assertFalse(voice_worker.lift(np.zeros(1280,dtype=np.int16)).any())
        quiet_words=duplex.transcribe(stt,raised.astype('float32')/32768)
        print('Soft speech',quiet_words)
        self.assertIn('computer',quiet_words.lower())
        text=duplex.transcribe(stt,clean)
        print('STT',text)
        self.assertIn('computer',text.lower())
        self.assertTrue(duplex.transcribe(stt,clean,True))
        who=duplex.Identity(load=False)
        who.ref=who.vector(clean)
        self.assertTrue(who.match(clean))
        self.assertFalse(who.match(clean[:300]))
        # Emulate a delayed attenuated speaker echo without opening any audio device.
        far=np.tile(signal,3)
        mic=np.r_[np.zeros(1280),far[:-1280]*.55].astype('int16')
        echo=duplex.Echo(80)
        processed=np.concatenate([echo.clean(mic[i:i+160],far[i:i+160]) for i in range(0,len(far)-159,160)])
        def energy(v):
            return float(np.mean(v[48000:].astype('float64')**2))
        ratio=energy(processed)/energy(mic[:len(processed)])
        print('Synthetic echo residual power fraction',round(ratio,5))
        self.assertLess(ratio,.3)
        near=duplex.synth(speaker,'Stop for a second. Show me the weather in Kuala Lumpur.')
        offset=len(signal)+12800
        mix=mic.astype('int32')
        mix[offset:offset+len(near)]+=near
        mix=mix.clip(-32768,32767).astype('int16')
        echo=duplex.Echo(80)
        recovered=np.concatenate([echo.clean(mix[i:i+160],far[i:i+160]) for i in range(0,len(far)-159,160)])
        interruption=recovered[offset:offset+len(near)].astype('float32')/32768
        words=duplex.transcribe(stt,interruption)
        print('Double talk',words)
        self.assertIn('weather',words.lower())
        self.assertNotIn('computer',words.lower())
        self.assertGreater(np.std(interruption),.001)
        self.assertGreater(duplex.window('Anything else?'),duplex.window('Finished.'))
        self.assertTrue(any(max(vad(clean[i:i+2560].copy())[-3:])>.66 for i in range(0,len(clean)-2560,1280)))


if __name__=='__main__':
    unittest.main()
