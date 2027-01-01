"""The looper with Roland's own code around it, for test_loop_mix.py: recorder, block writer and disk service (Rec), voice stop, fades and levels (M),
and the record stream without a voice that a mix take uses (X). The boot ROM's audio interrupt and the drive are modelled."""
import sys, struct, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_loop_join as J
bm=J.bm; T=J.test_v09; F0D8,F0DA,F0DC,F0DE,STAGE=J.F0D8,J.F0DA,J.F0DC,J.F0DE,J.STAGE; F0D9,F0DB=0xFFF0D9,0xFFF0DB


class Rec(J.Eng):
    def __init__(s,image,labels,kb,seek,mono,busy,asy):
        super().__init__(image,labels,kb,seek,0,mono); e=s.e; s.card={}; s.rect={}; s.note=[]; s.take=0; s.nrec=0; s.busyms=busy; s.asy=asy; s.job=None; s.lostb=0; s.bad=[]; s.writes=[]; s.ptr0=None
        e.native+=[(0x104856,0x1048E6),(0x109980,0x109998),(0x109E1A,0x109F7E),(0x122BDC,0x122C1A),(0x14EF92,0x14F16C),(0x14E928,0x14E9F4)]
        for a in (0x122BDC,): e.stubs.pop(a,None)
        rom=[p for p in (os.path.join(os.path.dirname(os.path.abspath(__file__)),*u,'dump','BOOTROM.BIN') for u in (('..',),('..','..','..'))) if os.path.exists(p)]
        if rom and hasattr(bm,'BL_X'):                             # v2.42: the blend runs, too (on made-up data; test_loop_blend.py has the sound)
            e.boot=open(rom[0],'rb').read(); e.native+=[(0x3000,0x7000),(0x106142,0x106198)]; e.stubs[0x4002C8]=lambda e:s.wait(5)
        e.stubs[0x4003AC]=s.write; e.stubs[bm.PAD_REFRESH]=s.refresh
        fl=[100+(3*i+1 if i%2==0 else 3*i) for i in range(400)]
        for a,b in zip(fl,fl[1:]+[0xFFFF]): e.ww(T.CHAIN+2*a,b)
        for i,v in enumerate((fl[0],fl[-1],len(fl),0xFFFF)): e.ww(0x411B6A+2*i,v)
        for i in range(0x800): e.ww(T.WAVES+8*i+2,0xFFFF)
        for i in range(4): e.wb(0x403302+i,e.rb(0x403302+i))
        e.wb(0x4032D4,0xFF)
    def refresh(s,e):
        for _ in range(int(s.busyms)): s.wait(1)
    def nest(s,addr,**r):
        e=s.e; keep=e.er[7]; pc=e.pc
        for k,v in r.items(): e.s32(int(k[2:]),v)
        e.er[7]-=64; st=e.stubs.pop(addr,None); e.call(addr,sp=e.er[7]); e.er[7],e.pc=keep,pc
        if st: e.stubs[addr]=st
    def tagof(s,a): return s.mem.get(a&~511)
    def finish(s):
        if s.job:
            lba,n,fr=s.job[1:4]
            for k in range(s.job[4],n): s.card[lba+k]=s.mem.get(fr+512*k)
            s.job=None; s.e.wb(0x401000,0)
    def write(s,e):
        lba,n,fr=e.g32(0),e.g8(9),e.rl(e.er[7])
        if s.job: s.bad.append('WRITE while a write runs at %d'%s.t)
        s.writes.append((round(s.t),lba//64+2,hex(fr),s.mem.get(fr)))
        s.job=[s.t+s.seek,lba,n,fr,0]; e.wb(0x401000,0x30)
        if not s.asy: 
            while s.job: s.wait(.2)
    def read(s,e):
        if s.job: s.bad.append('READ while a write runs at %d'%s.t)
        lba,n,to=e.g32(0),e.g8(9),e.rl(e.er[7]); s.reads+=1; s.wait(s.seek+n*.5/s.kb_ms)
        for k in range(n): s.mem[to+512*k]=s.card.get(lba+k,(lba//64+2,lba%64+k))
        e.ww(to,0x0101); e.wl(to+512*n-4,0)                    # (the data came: the card build's mark is gone, cf_patch.py RGUARD)
    def audio(s):
        if not hasattr(s,'job'): return super().audio()
        e=s.e; per=16/44.1*1000/e.rw(bm.VARI_PM)*(1 if e.rb(bm.SONG_44K)==1 else 44.1/32); goal=s.t
        while s.tick<=goal:
            t0=s.tick
            if s.job:                                              # the drive takes its sectors one by one
                while s.job[4]<s.job[2] and s.job[0]+s.job[4]*.5/s.kb_ms<=t0: s.card[s.job[1]+s.job[4]]=s.mem.get(s.job[3]+512*s.job[4]); s.job[4]+=1
                if s.job[4]>=s.job[2]: s.job=None; e.wb(0x401000,0)
            on=e.rb(F0DB)
            if e.rb(F0D9):                                    # boot ROM 0x740-0x828
                ptr=e.rl(0xFFEF14); s.mem[ptr&~511]=(0x8000+s.take,s.nrec); s.recat=ptr
                ptr+=12 if s.mono else 24; s.nunits+=1; s.rect.setdefault(s.take,[]).append(t0)
                if ptr&511<(12 if s.mono else 24) or True: s.nrec=0
                if ptr==e.rl(0xFFEF18):
                    k=e.rb(0xFFEF1C)
                    if e.rb(0xFFEF20+(k+1&3))&1: s.lostb+=1        # the block after this one was never written: gone
                    e.wb(0xFFEF20+k,1); k=k+1&3; e.wb(0xFFEF1C,k); e.wb(0xFFEF20+k,2); ptr=e.rl(0xFFEF24+4*k); e.wl(0xFFEF18,ptr+0x7FF8); s.blkno+=1
                e.wl(0xFFEF14,ptr); s.mem[s.recat&~511]=(0x8000+s.take*256+s.blkno_of(s.recat),(s.recat&0x7FFF)>>9)
            commit=e.rb(F0DC)&0x20; m=e.rb(F0DE)
            keep=s.t; s.t=t0; J.Eng.audio(s); s.t=keep             # voices + commit (one step)
            if commit:
                e.wb(F0D9,on)
                if on&m:
                    for i in range(0x20): e.wb(0xFFEF14+i,e.rb(0xFFEFF4+i))
                    s.blkno=0; s.nunits=0; s.rect[s.take]=[]; s.first=e.rl(0xFFEF14); s.wrap=s.first&~0x7FFF
    def blkno_of(s,a):
        return s.blkno-(1 if (a&~0x7FFF)!=(s.e.rl(0xFFEF14)&~0x7FFF) or False else 0) if False else s.cur(a)
    def cur(s,a):
        b=a&~0x7FFF
        if b!=getattr(s,'lastb',None) or s.nunits==1: s.lastb=b; s.bn=0 if s.nunits==1 else s.bn+1
        return s.bn
    def stock22(s,e):
        ev=e.g16(0)
        if ev==0:
            super().stock22(e); s.take+=1; e.wb(0x40330E,8); own=e.rb(bm.V_OWNER+3)
            s.nest(0x14EF92,er0=0x0503)
            for i in range(32): e.wb(0x4277D8+i,T.EMPTY[i])
            e.wb(0x4277D8+14,0x80 if s.mono else 0); s.t_on=s.t; s.nest(0x14F0C6,er0=0x4277D8); s.rch=e.rb(0x4032D4); s.ring=e.rl(0xFFEF24)
            s.note.append('take %d at %d: channel %d ring %06X, voices %s (4th was %02X)'%(s.take,s.t,s.rch,s.ring,['%02X'%e.rb(bm.V_OWNER+c) for c in range(4)],own))
        elif ev==bm.EV_STOCK_FINISH and s.rec_start is not None:
            s.nest(0x14F12A); n=0
            while e.rb(0x422138)&0x80 and n<4000: s.nest(bm.DISK_SERVICE); s.wait(.1); n+=1
            if n>=4000: s.bad.append('the flush never ends')
            e.s16(0,ev); super().stock22(e); s.check()
        else: super().stock22(e)
    def check(s):
        e=s.e
        while s.job: s.wait(.2)
        ent=bytes(e.rb(0x4277D8+i) for i in range(16)); st,en,lp,w,fl,lv=struct.unpack('>IIIHBB',ent); b=e.rw(T.WAVES+8*w+2); ch=[]; 
        while b!=0xFFFF and len(ch)<200: ch.append(b); b=e.rw(T.CHAIN+2*b)
        per=0x8000//(12 if s.mono else 24); want=-(-s.nunits//per); wrong=[]; got=[]
        for i,c in enumerate(ch):
            secs=[s.card.get((c-2)*64+k) for k in range(64)]; last=i==len(ch)-1; n=64 if not last else (en&0x7FFF)//512
            seen={x[0] if x else None for x in secs[:n]}; got.append(sorted('old' if x is None else '%X'%x for x in seen)); 
            if seen and seen!={0x8000+s.take*256+i}: wrong.append((i,got[-1]))
        s.note.append('   take %d: %d units, %d blocks came in, %d on the card, entry %08X-%08X wave %d; lost %d; WRONG: %s'%(s.take,s.nunits,want,len(ch),st,en,w,s.lostb,wrong[:6]))
        s.entry8=ent
    def stock23(s,e):
        if e.g16(0)==2 and not s.lost:
            s.lock(1); st,en,lp,w,fl,lv=struct.unpack('>IIIHBB',s.entry8); s.pads[e.rb(bm.SMP_PAD)]=bytearray(struct.pack('>IIIHBB',st,en,st,w,5,100)+bytes(16)); return
        super().stock23(e)
    def new_wave(s,*a): raise Exception('fake take')


class M(Rec):
    def __init__(s,*a):
        super().__init__(*a); e=s.e; s.lev={c:None for c in range(4)}; s.ev=[]; s.loud={}
        e.native+=[(0x13704A,0x13735E),(0x137448,0x13749E),(0x13761C,0x1376A4),(0x14EE20,0x14EEAA),(0x14F16C,0x14F27E),(0x14F3F4,0x14F5BE),(0x135882,0x1358E8),(0x13593E,0x135A40),(0x14E83A,0x14E85E),(0x14E476,0x14E492),(0x14E928,0x14E9F4)]
        for a in (bm.STOP_PAD,bm.ALL_PADS_OFF,bm.STRIP_PUSH): e.stubs.pop(a,None)
        e.stubs[0x120790]=s.level
        for a in (0x1207D6,0x135B10,0x135910,0x1384BC,0x1361FE,0x120946,0x135ED8): e.stubs[a]=lambda e:None
        for a in (0x1358E8,): e.stubs[a]=lambda e:s.setl(e.g8(0),0,'off')
        e.wl(0x43B6D8,8); e.wl(0x43B300,0x137000); e.ww(0x43B654+16,9); e.ww(0x43B654+18,6); e.ww(0x43B654+0x14,1)
        for k in range(8): e.wl(0x43DF00+4*k,0x137000)
        e.wl(0x40323E,0x43DF00)
        for st in range(7): e.wb(0x426DDE+18*st+4,127)
        for c in range(4): e.wl(bm.V_CB+4*c,bm.V_CB_NONE); e.wb(bm.V_MULT+c,0x80); e.wb(0x43B6C0+c,100)
    def setl(s,c,v,why=''):
        if s.lev[c]!=v: s.ev.append((round(s.t),c,v,'%02X'%s.e.rb(bm.V_OWNER+c)))
        s.lev[c]=v
    def level(s,e): s.setl(e.g16(0)&3,e.g16(8))
    def audio(s):
        super().audio()
        if not hasattr(s,'lev'): return
        e=s.e; mu=e.rb(bm.LMUTE)
        for i in range(e.rb(bm.NLAYER)):
            p=e.rb(bm.LAYPAD+i); v=e.rb(bm.V_OF_PAD+p)
            if v<4 and e.rb(bm.V_OWNER+v)==0x10+p and e.rb(J.F0D8)>>v&1 and mu>>i&1 and s.lev[v]: s.loud.setdefault(i,[s.t,s.t,0]); s.loud[i][1]=s.t; s.loud[i][2]+=1
    def stock23(s,e): e.wb(0x40330E,0); super().stock23(e)
    def run(s,ms):
        end=s.t+ms
        while s.t<end:
            s.commit(); s.call(s.handlers[s.screen],6); s.wait(3)
            for _ in range(3): s.call(bm.DISK_SERVICE); s.call(0x14F16C); s.wait(1)
        s.commit()


class X(M):
    def __init__(s,*a):
        super().__init__(*a); e=s.e; s.coef={}; e.wb(bm.BOOTSND,1); s.stops=[]
        e.native+=[(0x14E6A6,0x14E706),(0x109980,0x109998)]
        e.stubs[bm.COEF_MAKE]=lambda e:e.s32(0,e.g16(1)&0xFF); e.stubs[bm.COEF_PUT]=lambda e:s.coef.__setitem__(e.g16(0),e.g32(1))
        for x in (0x141C14,): e.stubs[x]=lambda e:e.s16(0,0)
        e.stubs[0x10009E]=lambda e:e.wb(0x40330E,e.g8(8))
    def clock(s,e): e.wl(0xFFF0E0,int(s.t)); super().clock(e)             # the boot ROM's ms counter (the fade's end)
    def stock22(s,e):
        if e.g16(0)==0 and e.rb(bm.LMIXT)&1:
            T.Sim.stock22(s,e); s.take+=1; own=[e.rb(bm.V_OWNER+c) for c in range(4)]
            s.nest(0x14E6A6,er0=0x0801); s.nest(0x14EF92,er0=0x0503)
            for i in range(32): e.wb(0x4277D8+i,T.EMPTY[i])
            e.wb(0x4277D8+14,0x80 if s.mono else 0); s.t_on=s.t; s.nest(0x14F0C6,er0=0x4277D8)
            s.mixring=[e.rl(0xFFEF24+4*k) for k in range(4)]; s.note.append('MIX take at %d: record mask %02X, ring %s, voices %s -> %s, monitor %02X, busy %02X'%(s.t,e.rb(F0D9),['%X'%x for x in s.mixring],['%02X'%x for x in own],['%02X'%e.rb(bm.V_OWNER+c) for c in range(4)],e.rb(0x4032D4),e.rb(0x40330E))); return
        super().stock22(e)
