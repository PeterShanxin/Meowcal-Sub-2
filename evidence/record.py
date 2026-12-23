"""Draw invented captions beside a watermark and keep what Windows OCR reads in every pass."""
import asyncio, json, math, random, sys, time
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from meocosub2 import capture, native_ocr
F="C:\\Windows\\Fonts\\"
LANG={'en':('en-US',F+'arialbd.ttf',["We have to leave before dark.","I thought you were already gone.","Where did you hide the letter?","Nobody told me about the meeting.","The last train left an hour ago.","No."]),
 'zh':('zh-Hans-CN',F+'msyhbd.ttc',["我们必须在天黑之前离开","我还以为你早就已经走了","你到底把那封信藏在哪里","没有人告诉我今天要开会","最后一班火车一小时前开走了","不行"])}
COL={'white':(255,255,255),'yellow':(255,221,0)}
W,H=1440,220
def bg(kind,t):
    im=Image.new('RGB',(W,H)); px=ImageDraw.Draw(im)
    if kind=='dark':
        for x in range(0,W,8):
            v=30+int(18*math.sin((x+t*9)/170)); px.rectangle([x,0,x+8,H],fill=(v,v+4,v+14))
        for i in range(6):
            x=(i*260+t*7)%W; px.ellipse([x,20+i*18,x+190,160+i*10],fill=(60,48,40+i*8))
    elif kind=='field':
        for x in range(0,W,8):
            g=205+int(30*math.sin((x+t*9)/140)); px.rectangle([x,0,x+8,H],fill=(150+int(70*math.sin((x-t*5)/260)),g,60))
        for i in range(7):
            x=(i*230+t*7)%W; px.ellipse([x,10+i*15,x+150,130+i*10],fill=(240,215-i*8,70))
    else:
        for y in range(0,H,10):
            for x in range(0,W,10):
                r=random.Random((x+t*10)//10*977+y); b=r.randint(60,185); px.rectangle([x,y,x+10,y+10],fill=(b,int(b*r.uniform(.7,1)),int(b*r.uniform(.5,.9))))
    return im.filter(ImageFilter.GaussianBlur(3 if kind!='mixed' else 5))
def text(im,s,font,size,cx,cy,fill,alpha=255,outline=3):
    f=ImageFont.truetype(font,size); d=ImageDraw.Draw(im,'RGBA')
    d.text((cx,cy),s,font=f,anchor='mm',fill=fill+(alpha,),stroke_width=outline,stroke_fill=(12,12,12,alpha))
EN=F+'arialbd.ttf'
MARKS={'none':None,'inline':('SkyView TV',24,1330,112),'corner':('SkyView TV',30,1290,40),'big':('SkyView TV',42,1300,112)}
async def main():
    langs=native_ocr.available_languages(); print('readers',langs)
    out={}; t0=time.time(); n=0
    for l,(tag,font,cues) in list(LANG.items())[1:]:
        if tag not in langs: print('no',tag); continue
        raw_first=capture._should_try_raw_first(tag)
        for c in COL:
            for m in MARKS:
                for b in ('dark','field','mixed'):
                    frames=[]; t=0
                    for cue in cues:
                        for k in range(11):
                            im=bg(b,t); t+=1
                            if k<7: text(im,cue,font,46,W//2-(120 if m in('inline','big') else 0),150 if m=='corner' else 110,COL[c])
                            if MARKS[m]:
                                s,size,x,y=MARKS[m]; text(im,s,EN,size,x,y,(255,255,255),235,1)
                            passes=[im,capture.preprocess_for_ocr(im)]
                            if not raw_first: passes.reverse()
                            passes.append(capture.preprocess_white_text_for_ocr(im))
                            reads=[]
                            for p in passes:
                                r=await native_ocr._recognize_response(p,tag,20.0,'windows',2,None)
                                reads.append({k2:r.get(k2) for k2 in ('text','lines','boxes')}); n+=1
                            frames.append({'cue':cue if k<7 else None,'reads':reads})
                    out[f'{l}_{c}_{m}_{b}']=frames
    json.dump(out,open(sys.argv[1],'w',encoding='utf-8'),ensure_ascii=False)
    print(n,round(time.time()-t0,1)); native_ocr.shutdown()
    import base64,lzma
    packed=base64.b64encode(lzma.compress(json.dumps(out,ensure_ascii=False).encode())).decode()
    for i in range(0,len(packed),4000): print('DATA',packed[i:i+4000])
asyncio.run(main())
