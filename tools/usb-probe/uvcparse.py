import struct, sys, uuid
d = open(sys.argv[1], 'rb').read()
i = 0; cur_if = None; cur_cls = None; fmt = None
GUIDS = {'59555932': 'YUY2', '32595559': 'YUY2', '3231564e': 'NV12', '30323449': 'I420', '59565955': 'UYVY'}
while i < len(d):
    L, T = d[i], d[i+1]; b = d[i:i+L]
    if L == 0: break
    if T == 4:
        cur_if = (b[2], b[3]); cur_cls = (b[5], b[6]); print(f"\nIF {b[2]} alt {b[3]} class {b[5]:02x}/{b[6]:02x} eps={b[4]}")
    elif T == 5:
        mps = struct.unpack_from('<H', b, 4)[0]
        print(f"  EP 0x{b[2]:02x} attr={b[3]&3} ({['ctrl','iso','bulk','int'][b[3]&3]}) maxpkt={mps&0x7ff} mult={(mps>>11)&3} interval={b[6]}")
    elif T == 0x30:
        print(f"    SS companion maxburst={b[2]} attr={b[3]} bytesPerInterval={struct.unpack_from('<H',b,4)[0]}")
    elif T == 0x24 and cur_cls == (0x0e, 0x02):
        st = b[2]
        if st == 0x01 and L > 13:  # VS input header
            print(f"  VS_INPUT_HEADER formats={b[3]} still={b[9] if L>9 else '?'}")
        elif st in (0x04, 0x06, 0x10):
            if st == 0x04:
                g = b[5:21].hex()[:8]; name = GUIDS.get(g, g)
                print(f"  FORMAT #{b[3]} UNCOMPRESSED {name} bpp={b[21]} frames={b[4]}")
            elif st == 0x06: print(f"  FORMAT #{b[3]} MJPEG frames={b[4]}")
            else: print(f"  FORMAT #{b[3]} FRAME_BASED frames={b[4]} guid={b[5:21].hex()[:8]}")
            fmt = st
        elif st in (0x05, 0x07, 0x11):
            w, h = struct.unpack_from('<HH', b, 5)
            if st == 0x11:
                n = b[21]; base = 26
            else:
                n = b[25]; base = 26
            iv = [struct.unpack_from('<I', b, base+4*k)[0] for k in range(n)] if n else []
            fps = ', '.join(f"{1e7/x:.2f}" for x in iv) if iv else 'continuous'
            maxbuf = struct.unpack_from('<I', b, 17)[0] if st != 0x11 else 0
            print(f"    FRAME #{b[3]} {w}x{h} fps=[{fps}] maxFrameBuf={maxbuf}")
        elif st == 0x0d:
            print(f"  COLORMATCHING prim={b[3]} xfer={b[4]} matrix={b[5]}")
    i += L
