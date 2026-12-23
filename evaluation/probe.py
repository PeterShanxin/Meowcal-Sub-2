import json, urllib.request, pathlib
def post(p):
    r = urllib.request.Request("http://127.0.0.1:18799/v1/chat/completions", json.dumps({"messages":[{"role":"user","content":p}],"max_tokens":60,"temperature":0.3,"top_k":20,"top_p":0.6,"repeat_penalty":1.05}).encode(), {"Content-Type":"application/json"})
    return json.load(urllib.request.urlopen(r, timeout=120))["choices"][0]["message"]["content"].strip()
T="将以下文本翻译为%s，注意只需要输出翻译后的结果，不要额外解释：\n\n%s"
en={"phrase":["Port Ellis","Kestrel Point","Kim Doyle","Black Lotus","Marlow Shipping","Vantage Labs","Pier 9","Ember Guard","Mary Jane Watson","New Haven","Iron Bank","John Snow"],
    "single":["Brightwater","Brightline","Thornwood","Shard","Holloway","Hope","Saltmere","Wardens","Osei","Northwind"]}
ec={"phrase":["I work for the %s.","This is %s.","Have you heard of %s?","We talked about %s."],"single":["My name is %s.","This is %s.","I'm from %s."]}
zh={"title":["宋公公","钱掌柜","白师妹","沈师兄","宋大哥","方总","李医生","苏老师","周队长","许教授","何警官","张叔","王阿姨"],
    "name":["小满","白露","石头","老周","阿蛮","小七","许嘉文","芙莉莲","明月"],
    "place":["雾港","北岭","落霞山","尼斯湖","横滨市","黄石基地"],"thing":["龙吟剑","熊猫号","夜巡队","天衡集团"]}
zc={"title":["我叫%s。","这位是%s。","他是%s。","我是%s。"],"name":["我叫%s。","这位是%s。"],"place":["我来自%s。","这里是%s。"],"thing":["这就是%s。","我在%s工作。","这是%s。"]}
out={}
for N,C,l in ((en,ec,"中文"),(zh,zc,"英语")):
    for k,ns in N.items():
        for n in ns:
            for c in C[k]: out[n+" | "+c]=[post(T%(l,c%n)) for _ in range(2)]
p=pathlib.Path("results"); p.mkdir(exist_ok=True); (p/"probe.txt").write_text("\n".join(f"{k} => {v}" for k,v in out.items()),encoding="utf-8")
