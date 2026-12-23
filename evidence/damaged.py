"""Translate invented lines with misread characters and keep every raw answer."""
import asyncio, json, random, sys, time
from meocosub2 import engine, translator
from meocosub2.live_translation import LiveTranslator
ZH="""我们必须在天黑之前离开这里
你到底把那封信藏在哪里了
没有人告诉我今天要开会
最后一班火车一个小时前就开走了
等一下，你听见什么声音了吗
别担心，他们很快就会回来的
这件事你最好不要告诉你妈妈
我从来没有见过这么大的雪
医生说他需要好好休息几天
把门关上，外面太冷了
你为什么不早点告诉我真相
我们已经在这里等了三个小时
他昨天晚上根本没有回家
快跑！他们已经发现我们了
这把钥匙打不开那扇门
对不起，我不是故意要伤害你
你确定这是我们要找的地方吗
钱已经放在老地方了
我只想安安静静地吃顿饭
要是当初听你的话就好了
那条路已经被大水冲断了
你先走，我随后就到
我怎么知道你说的是真的
这里的一切都跟以前不一样了
别动！把手举起来
他答应过我不会再喝酒了
明天早上六点在码头见
我好像在什么地方见过你
你们有没有看到一只黑色的猫
好吧，这次就听你的""".splitlines()
NOISE="口日曰目白自田由甲申木本末未土士工王玉主人入八大太犬天夫刀力又双反友厂广丿丶一二三十千干于于乂卜下上止正己已巳弓引丬氵讠亻彳宀冖"
def damage(text, share, rng):
    out=[]
    for ch in text:
        if '\u4e00'<=ch<='\u9fff' and rng.random()<share:
            roll=rng.random()
            if roll<.15: continue
            out.append(rng.choice(NOISE))
            if roll>.9: out.append(rng.choice("0|'.,-"))
        else: out.append(ch)
    return ''.join(out)
async def main():
    t=time.time(); engine.install_engine()
    while engine.status().phase=='installing': await asyncio.sleep(2)
    print(engine.status(), round(time.time()-t),flush=True)
    t=time.time(); await engine.ensure_ready(); print('ready',round(time.time()-t,1))
    rows=[]
    for share in (0.0,0.25,0.45,0.65,0.85):
        client=translator.TranslationClient(60.0); raws=[]
        inner=client._complete
        async def keep(prompt, inner=inner, raws=raws):
            answer=await inner(prompt); raws.append((prompt,answer)); return answer
        client._complete=keep
        live=LiveTranslator(client,'zh-CN','en'); rng=random.Random(int(share*100))
        for line in ZH:
            read=damage(line,share,rng); raws.clear(); context=list(live._context); t=time.time()
            answer=await live.translate(read)
            rows.append({'share':share,'line':line,'read':read,'context':context,'raws':[r for _,r in raws],'answer':answer,'s':round(time.time()-t,2)})
        part=[r for r in rows if r['share']==share]
        print(share,'blank',sum(not r['answer'] for r in part),'raw empty',sum(not r['raws'][0].strip() for r in part if r['raws']),'of',len(part),flush=True)
    json.dump(rows,open(sys.argv[1],'w',encoding='utf-8'),ensure_ascii=False,indent=1)
    engine.shutdown()
    for r in rows:
        if not r['answer'] or len(r['raws'])>1: print('ROW',json.dumps(r,ensure_ascii=False))
asyncio.run(main())
# fixed
