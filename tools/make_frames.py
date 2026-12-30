"""Draw the New Year party frames into static/frames.

    python tools/make_frames.py <folder with Dela.ttf and Limelight.ttf>

Fonts: Dela Gothic One and Limelight, from github.com/google/fonts (Open Font License).
Only solid panel inks are used, so nothing here gets dithered. Photo and note
positions are in frames.py; keep the two in step. For another year, change YEAR
and give digit() and frames.py whatever they need.
"""
import math, random, sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import eink
FONTS, YEAR = sys.argv[1], '2027'
W, H, Q = 480, 800, 4
K, WH, GR, BL, RD, YE, OR = range(7)


class Card:
    def __init__(s,bg): s.im=Image.new('P',(W,H),bg); s.im.putpalette(eink._flat(eink.QUANTISE))
    def ink(s,ink,fn):                       # draw at 4x, threshold: crisp edges, no in-between colours
        m=Image.new('L',(W*Q,H*Q),0); fn(Pen(m)); m=m.resize((W,H),Image.Resampling.BOX).point(lambda v:255 if v>=128 else 0); s.im.paste(ink,(0,0),m)
    def view(s): o=s.im.copy(); o.putpalette(eink._flat(eink.INKS)); return o.convert('RGB')
class Pen:
    def __init__(s,m): s.d=ImageDraw.Draw(m)
    def poly(s,p,f=255): s.d.polygon([(x*Q,y*Q) for x,y in p],fill=f)
    def disc(s,x,y,r,f=255): s.d.ellipse([(x-r)*Q,(y-r)*Q,(x+r)*Q,(y+r)*Q],fill=f)
    def pie(s,x,y,r,a,b,f=255): s.d.pieslice([(x-r)*Q,(y-r)*Q,(x+r)*Q,(y+r)*Q],a,b,fill=f)
    def rect(s,x,y,w,h,f=255): s.d.rectangle([x*Q,y*Q,(x+w)*Q-1,(y+h)*Q-1],fill=f)
    def line(s,a,b,c,e,w,f=255): s.d.line([a*Q,b*Q,c*Q,e*Q],fill=f,width=round(w*Q))
    def arc(s,x,y,r,a,b,w): s.d.arc([(x-r)*Q,(y-r)*Q,(x+r)*Q,(y+r)*Q],a,b,fill=255,width=round(w*Q))
    def text(s,x,y,t,face,size,anchor='mm',wght=None):
        f=ImageFont.truetype(face,size*Q)
        if wght: f.set_variation_by_axes([wght])
        s.d.text((x*Q,y*Q),t,font=f,fill=255,anchor=anchor)
def burst(c,x,y,r,n,ink,ink2,rot=0,hole=.28):
    ang=lambda i:rot+2*math.pi*i/n
    c.ink(ink,lambda p:[p.poly([(x+math.cos(ang(i)-.012)*r*hole,y+math.sin(ang(i)-.012)*r*hole),(x+math.cos(ang(i)-.035)*r*.8,y+math.sin(ang(i)-.035)*r*.8),(x+math.cos(ang(i)+.035)*r*.8,y+math.sin(ang(i)+.035)*r*.8),(x+math.cos(ang(i)+.012)*r*hole,y+math.sin(ang(i)+.012)*r*hole)]) for i in range(n)])
    c.ink(ink2,lambda p:[p.disc(x+math.cos(ang(i))*r*.93,y+math.sin(ang(i))*r*.93,max(3,r*.035)) for i in range(n)]+[p.disc(x+math.cos(ang(i+.5))*r*.62,y+math.sin(ang(i+.5))*r*.62,max(2.5,r*.026)) for i in range(n)])

def curve(a, ctrl, b, n=16):
    return [tuple((1-t)**2*a[i] + 2*t*(1-t)*ctrl[i] + t*t*b[i] for i in (0, 1)) for t in (j/n for j in range(n+1))]


def shell(back, front, tip, base):
    """One Opera House sail: a full curve up the back to a point, a hollow one down the front."""
    (tx, ty), h = tip, base - tip[1]
    return (curve((back, base), (back + (tx-back)*.12, ty + h*.22), tip)
            + curve(tip, (front + (tx-front)*.15, ty + h*.45), (front, base)))


def harbour(label):
    c = Card(K)
    burst(c, 70, 95, 150, 18, YE, OR); burst(c, 420, 70, 130, 16, RD, WH, .1)
    burst(c, 455, 430, 120, 16, BL, YE, .2); burst(c, 18, 480, 110, 14, GR, WH)
    base = 722

    def bridge(p):
        cx, r, cy = 136, 178, 822                       # arch from pylon to pylon
        for off, wd in ((0, 6), (22, 4)):
            p.arc(cx, cy, r-off, 220, 320, wd)
        for i in range(-6, 7):
            x = cx + i*19
            p.line(x, cy - math.sqrt(r*r - (x-cx)**2), x, 712, 2.5)
        p.rect(0, 706, 290, 8)
        for x in (8, 236):
            p.rect(x, 668, 26, 60)
    c.ink(BL, bridge)
    # Sails, back to front; each gets a black edge so they read as separate shells
    for back, front, tip in ((350, 298, (296, 672)), (330, 400, (392, 640)), (366, 428, (426, 656)), (402, 454, (456, 678))):
        pts = shell(back, front, tip, base)
        c.ink(K, lambda p: [p.poly([(x+dx, y+dy) for x, y in pts]) for dx in (-4, 0, 4) for dy in (-4, 0)])
        c.ink(WH, lambda p: p.poly(pts))
    c.ink(OR, lambda p: p.rect(292, base, 170, 8))
    # Polaroid
    turn = math.radians(3)
    corners = [(-198, -278), (198, -278), (198, 278), (-198, 278)]
    c.ink(WH, lambda p: p.poly([(240 + x*math.cos(turn) - y*math.sin(turn), 326 + x*math.sin(turn) + y*math.cos(turn)) for x, y in corners]))
    f = ImageFont.truetype(FONTS + '/Dela.ttf', 66*Q)
    boxes = [f.getbbox(ch) for ch in label]
    gap = (26 if len(label) == 4 else 44)*Q  # NYE is shorter, so space it out
    left = (W*Q - sum(b[2]-b[0] for b in boxes) - gap*(len(label)-1))/2

    def word(p):
        x = left
        for ch, b in zip(label, boxes):
            p.d.text((x-b[0], 764*Q), ch, font=f, fill=255, anchor='lm')
            x += b[2]-b[0]+gap
    c.ink(YE, word)
    return c


def digit(c,ch,x,y,w,h,inks):
    a,b,d=inks; u=w/2; t=h*.25
    if ch=='2':
        c.ink(a,lambda p:p.pie(x+u,y+u,u,180,360)); c.ink(b,lambda p:p.poly([(x+w,y+u),(x+w-t*1.5,y+u),(x,y+h-t),(x+t*1.9,y+h-t)])); c.ink(d,lambda p:p.rect(x,y+h-t,w,t))
    elif ch=='0':
        c.ink(a,lambda p:(p.pie(x+u,y+u,u,180,360),p.rect(x,y+u,u,h-w))); c.ink(b,lambda p:(p.pie(x+u,y+h-u,u,0,180),p.rect(x+u,y+u,u,h-w))); c.ink(d,lambda p:p.disc(x+u,y+h/2,u*.42))
    elif ch=='7':
        c.ink(a,lambda p:p.rect(x,y,w,t)); c.ink(b,lambda p:p.poly([(x+w,y+t),(x+w-t*1.5,y+t),(x+w*.12,y+h),(x+w*.12+t*1.35,y+h)])); c.ink(d,lambda p:p.disc(x+w*.18,y+t+w*.24,w*.13))
    elif ch=='6':
        c.ink(a,lambda p:p.pie(x+u,y+u,u,90,270) or p.rect(x,y+u,u,h-w)); c.ink(b,lambda p:p.disc(x+u,y+h-u,u)); c.ink(d,lambda p:p.disc(x+u,y+h-u,u*.4))
def letter(c,ch,x,y,w,h,inks):
    a,b,d=inks; t=w*.34
    if ch=='N':
        c.ink(a,lambda p:p.rect(x,y,t,h)); c.ink(b,lambda p:p.rect(x+w-t,y,t,h)); c.ink(d,lambda p:p.poly([(x,y),(x+t,y),(x+w,y+h),(x+w-t,y+h)]))
    elif ch=='Y':
        c.ink(a,lambda p:p.pie(x+w/2,y,w/2,0,180) or p.rect(x+w/2-t/2,y+w/2-6,t,h-w/2+6)); c.ink(b,lambda p:p.disc(x+w/2,y+w*.2,w*.12)); c.ink(d,lambda p:p.rect(x+w/2-t/2,y+h*.66,t,h*.34))
    elif ch=='E':
        c.ink(a,lambda p:p.rect(x,y,t,h)); c.ink(b,lambda p:p.rect(x+t,y,w-t,h*.27)); c.ink(d,lambda p:p.rect(x+t,y+h*.73,w-t,h*.27)); c.ink(BL,lambda p:p.rect(x+t,y+h*.37,w*.42,h*.26))
    else:
        c.ink(a,lambda p:p.poly([(x+w/2+(w/2 if i%2==0 else w*.2)*math.sin(i*math.pi/6),y+h/2-(w/2 if i%2==0 else w*.2)*math.cos(i*math.pi/6)) for i in range(12)])); c.ink(b,lambda p:p.disc(x+w/2,y+h/2,w*.13))
def cutouts(year):
    c=Card(WH)
    # On the wall yellow all but vanishes against the panel's off-white, so it only goes on dark inks here
    ink=[(RD,BL,K),(BL,GR,YE),(OR,RD,BL),(K,GR,RD)] if year[0]=='2' else [(RD,BL,K),(BL,YE,GR),(OR,RD,GR),(K,YE,K)]
    for i,ch in enumerate(year if year[0]=='2' else 'NYE*'): (digit if ch in '0267' else letter)(c,ch,14+i*116,14,104,150,ink[i])
    rng=random.Random(4); spots=[(24,640),(40,694),(18,744),(46,778),(456,640),(438,690),(462,742),(434,628)]
    for i,(x,y) in enumerate(spots):
        k=[RD,BL,OR,GR,RD,K][i%6]; r=rng.choice((9,11,13)); a=rng.random()*360
        c.ink(k,[lambda p:p.disc(x,y,r*.75),lambda p:p.pie(x,y,r*1.4,a,a+180),lambda p:p.poly([(x+r*1.2*math.cos(a+j*2.09),y+r*1.2*math.sin(a+j*2.09)) for j in range(3)])][i%3])
    return c

def deco(year):
    c=Card(K); cx,cy=240,520
    c.ink(YE,lambda p:[p.poly([(cx,cy),(cx+900*math.cos(math.radians(t-1.7)),cy+900*math.sin(math.radians(t-1.7))),(cx+900*math.cos(math.radians(t+1.7)),cy+900*math.sin(math.radians(t+1.7)))]) for t in range(180,361,9)])
    x,y,w,h=58,150,364,440
    c.ink(K,lambda p:p.poly([(104,0),(376,0),(330,140),(150,140)]))
    def arch(p,g,f=255): r=w/2+g; p.pie(cx,y+w/2,r,180,360,f); p.rect(x-g,y+w/2,w+2*g,h-w/2+g,f)
    for g,k in((30,K),(22,YE),(16,K),(10,YE),(6,K)): c.ink(k,lambda p:arch(p,g))
    m=Image.new('L',(w*Q,h*Q),0); d=ImageDraw.Draw(m); d.pieslice([0,0,w*Q,w*Q],180,360,fill=255); d.rectangle([0,w*Q//2,w*Q,h*Q],fill=255); m=m.resize((w,h),Image.Resampling.BOX).point(lambda v:255 if v>127 else 0)
    c.ink(K,lambda p:p.rect(0,618,480,182)); c.ink(YE,lambda p:(p.rect(0,618,480,5),p.rect(0,628,480,2.5)))
    c.ink(YE,lambda p:p.text(240,54,year,FONTS+'/Limelight.ttf',100))
    for sx in(0,480):
        for r,k in((74,YE),(66,K),(56,YE),(48,K),(38,YE),(30,K),(20,YE)): c.ink(k,lambda p:p.pie(sx,800,r,180,360))
    return c

def countdown(year):
    c=Card(BL); cx,cy=240,262
    c.ink(WH,lambda p:[p.poly([(cx,cy),(cx+700*math.cos(math.radians(t-1.1)),cy+700*math.sin(math.radians(t-1.1))),(cx+700*math.cos(math.radians(t+1.1)),cy+700*math.sin(math.radians(t+1.1)))]) for t in range(0,360,12)])
    c.ink(BL,lambda p:p.rect(0,520,480,280))
    c.ink(BL,lambda p:p.disc(cx,cy,246)); c.ink(K,lambda p:p.disc(cx,cy,234)); c.ink(YE,lambda p:p.disc(cx,cy,228)); c.ink(K,lambda p:p.disc(cx,cy,178))
    r=172; m=Image.new('L',(r*2*Q,)*2,0); ImageDraw.Draw(m).ellipse([0,0,r*2*Q-1,r*2*Q-1],fill=255); m=m.resize((r*2,r*2),Image.Resampling.BOX).point(lambda v:255 if v>127 else 0)
    c.ink(RD,lambda p:p.poly([(cx+rr*math.cos(math.radians(t)),cy+rr*math.sin(math.radians(t))) for rr,ts in((234,range(-126,-53,2)),(176,range(-54,-127,-2))) for t in ts]))
    def ring(ch,deg,size,ink,rad=203,face=None):
        f=ImageFont.truetype(FONTS+'/Dela.ttf',size*Q); g=Image.new('L',(120*Q,)*2,0); ImageDraw.Draw(g).text((60*Q,60*Q),ch,font=f,fill=255,anchor='mm')
        g=g.rotate(-deg,Image.Resampling.BICUBIC).resize((120,120),Image.Resampling.BOX).point(lambda v:255 if v>=128 else 0)
        c.im.paste(ink,(round(cx+rad*math.sin(math.radians(deg))-60),round(cy-rad*math.cos(math.radians(deg))-60)),g)
    step=17 if len(year)==4 else 19
    for i,ch in enumerate(year): ring(ch,(i-(len(year)-1)/2)*step,46,WH)
    for i in range(10): ring(str(10-i),50+i*(260/9),27,K)
    rng=random.Random(9)
    for i in range(26):
        x,y=rng.randrange(8,472),rng.randrange(752,794); a=rng.random()*6; k=[YE,RD,WH,OR,GR][i%5]
        c.ink(k,lambda p:p.poly([(x+7*math.cos(a+t),y+7*math.sin(a+t)) for t in(0,.9,3.14,4.04)]))
    return c

if __name__ == '__main__':
    for draw in (cutouts, harbour, deco, countdown):
        for label in ('NYE', YEAR):
            draw(label).im.save(ROOT / 'static/frames' / f'{draw.__name__}-{label}.png', optimize=True)
