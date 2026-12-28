"""bench test without the SP-808: send one captured LCD picture (34 rows x 24 bytes, pickled) to the panel over USB. python feed.py COM7 picture.pkl"""
import sys,pickle,time,serial
f=pickle.load(open(sys.argv[2],'rb')); s=serial.Serial(sys.argv[1],115200,timeout=3); time.sleep(.3); s.reset_input_buffer()
s.write(b'F'+b''.join(f[r*24:r*24+23] for r in range(34))); print(s.readline().decode(errors='replace').strip()); s.write(b'?'); print(s.readline().decode(errors='replace').strip())
