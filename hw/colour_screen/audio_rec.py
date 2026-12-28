"""Record the SP-808 audio tap (firmware/audio_tap) to WAV: one stereo file per pair.

usage: python audio_rec.py out --port COM7 --seconds 10      over USB
       python audio_rec.py out --wifi sp808.local            over Wi-Fi (name or address)
Writes out_A.wav and out_B.wav (16 bit). Lost packets become silence, so the length stays right.
"""
import argparse, socket, struct, time, wave

HEAD = struct.Struct('<4sIHH'); MAGIC = b'S8AU'


def packets_usb(port, until):
    import serial
    with serial.Serial(port, 115200, timeout=0.2) as s:
        s.write(b's'); buf = b''
        try:
            while time.time() < until:
                buf += s.read(16384)
                while True:
                    i = buf.find(MAGIC)
                    if i < 0: buf = buf[-3:]; break
                    buf = buf[i:]
                    if len(buf) < HEAD.size: break
                    n = HEAD.size + HEAD.unpack_from(buf)[3] * 8
                    if n > 1500: buf = buf[4:]; continue      # the magic turned up inside the audio
                    if len(buf) < n: break
                    yield buf[:n]; buf = buf[n:]
        finally:
            s.write(b'x')


def packets_wifi(host, until, port=8808):
    k = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); k.settimeout(0.3)
    k.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 20)
    addr = (socket.gethostbyname(host), port); hello = 0
    while time.time() < until:
        if time.time() - hello > 1: k.sendto(b'go', addr); hello = time.time()
        try: d = k.recv(2048)
        except (socket.timeout, ConnectionResetError): continue
        if d[:4] == MAGIC and len(d) >= HEAD.size and len(d) == HEAD.size + HEAD.unpack_from(d)[3] * 8: yield d


def record(source):
    """returns (rate, pcm bytes with 4 channels, packets, lost)"""
    pcm = bytearray(); last = None; count = lost = 0; rates = []
    for d in source:
        _, seq, r10, n = HEAD.unpack_from(d)
        if last is not None:
            gap = (seq - last - 1) & 0xFFFFFFFF
            if gap > 0x7FFFFFFF: continue                    # late or repeated
            if gap > 5000: gap = 0                           # the ESP restarted
            lost += gap; pcm += bytes(gap * n * 8)
        last = seq; count += 1; pcm += d[HEAD.size:]
        if r10: rates.append(r10 * 10)
    r = sorted(rates)[len(rates) // 2] if rates else 44100
    return min((32000, 44100, 48000), key=lambda x: abs(x - r)), bytes(pcm), count, lost


def save(name, rate, pcm):
    import numpy as np
    a = np.frombuffer(pcm, '<i2').reshape(-1, 4)
    for i, tag in enumerate('AB'):
        with wave.open(f'{name}_{tag}.wav', 'wb') as w:
            w.setnchannels(2); w.setsampwidth(2); w.setframerate(rate); w.writeframes(a[:, i * 2:i * 2 + 2].tobytes())
        print(f'{name}_{tag}.wav  peak {100 * int(abs(a[:, i * 2:i * 2 + 2].astype(int)).max()) // 32768} %')


if __name__ == '__main__':
    p = argparse.ArgumentParser(); p.add_argument('out'); p.add_argument('--port'); p.add_argument('--wifi')
    p.add_argument('--seconds', type=float, default=10); a = p.parse_args()
    if not (a.port or a.wifi): p.error('give --port or --wifi')
    until = time.time() + a.seconds
    rate, pcm, n, lost = record(packets_usb(a.port, until) if a.port else packets_wifi(a.wifi, until))
    if not n: raise SystemExit('no audio packets: is the ESP running, and does it report a clock?')
    print(f'{n} packets, {lost} lost, {rate} Hz, {len(pcm) / 8 / rate:.1f} s'); save(a.out, rate, pcm)
