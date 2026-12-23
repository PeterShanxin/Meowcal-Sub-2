"""Characters and cue words the Chinese name rules look for."""

from __future__ import annotations

from meocosub2.names.lexicon import words

SURNAMES = frozenset(
    "林陈周白顾王李张刘赵黄吴徐孙胡朱高何郭马罗梁宋郑谢韩唐冯董萧程曹袁邓许傅沈曾彭吕苏卢蒋蔡贾丁"
    "魏薛叶阎余潘杜戴夏钟汪田任姜范方石姚谭廖邹熊金陆郝孔崔康毛邱秦江史侯邵孟龙万段钱汤尹黎易常武"
    "乔贺赖龚文"
)
NICKNAME_PREFIXES = frozenset("老小阿")
# Function characters. A name holds none of them.
FUNCTION = frozenset(
    "的了是不在这那你我他她它们吗呢吧啊么就都也还又要会能说去来个一有没到看想知道好过得着把被给和与"
    "跟见回家什怎很太上下里从对"
)
# After a place cue a place may hold some of them: 离开上越市.
FUNCTION_AFTER_CUE = FUNCTION - set("上下里从对在到去来回开见看")
NOT_NICKNAMES = frozenset(
    words("老师 老板 小姐 小时 阿姨 老婆 老公 小孩 老家 老人 小心 小说 小钱 小王子 老天 老爷")
)
AFTER_SUBJECT = frozenset("说笑哭问喊叫在也还没把从去跟和是就又已都会能要")
# Characters that open an exclamation or an order, not a name.
OPENS_SPEECH = frozenset(
    "快干别走来去等看听停救跑逃喂嘿哇唉哎呀嗯啊不没好真太再还又都就才很最更请让给拿放打吃喝睡"
)
CLASSIFIERS = frozenset("座家所条片间栋位名只些种样整每各某该此全半几两百千万")

SURNAME_TITLES = words(
    "先生 小姐 老师 师兄 师姐 师妹 师弟 师父 公公 掌柜 总 哥 姐 叔 姨 大人 老板 队长 医生 警官"
)
ALWAYS_A_NAME = ("公公", "掌柜", "师妹", "师兄", "总")
TITLES = words(
    "大人 小姐 先生 大哥 大姐 姐姐 哥哥 老师 同学 前辈 学长 学姐 酱 君 桑 殿下 阁下 大叔 婆婆 "
    "爷爷 奶奶 队长 阿姨 师父 大师 陛下 公主 王子"
)
ROLES = words(
    "勇者 战士 僧侣 魔法使 魔法师 贤者 大魔法使 主教 神父 精灵 矮人 骑士 国王 女王 公主 王子 "
    "领主 村长 商人 剑士 弓手 牧师 法师 魔族 将军 队长 博士 教授 侦探 警官 医生"
)

PLACE_SUFFIXES = words("城 镇 村 市 县 山 港 岛 湖 河 谷 关 峰 基地 庄 寨 府")
PLACE_CUES = words("去 到 在 从 离开 来自 往 回")
ORGANIZATION_SUFFIXES = words("号 派 门 帮 宗 公司 集团 剑 刀")
WEAPONS = ("剑", "刀")
REGIONS = words("诸国 王国 帝国 公国 地区 地方 森林 大陆 都市 城堡 山脉 平原 沙漠 迷宫 神殿 街")
REALMS = ("诸国", "王国", "帝国", "公国")
BEFORE_PLACE = words("都市 城市 王国 帝国 村子 地区 村 镇 城 都")
AFTER_PLACE = REGIONS + words("郊外 附近 一带 境内 城外 城里 村 镇")

# The second pass over places: a suffix with the longest usable head before it.
LONG_PLACE_SUFFIXES = words(
    "医院 学院 大学 神社 车站 机场 教堂 寺 市 县 州 省 镇 村 城 港 岛 湖 山 河"
)
NOT_A_SUFFIX = words("城市 城镇 城堡 城墙 城门 县城 市场 市中心 山脉 岛国 港口")
# Characters after a one-character suffix that keep it a suffix: 湖上, 村民.
AFTER_SUFFIX = frozenset("上里边内外中前后附民")
LONG_PLACE_CUES = words("在 到 去 从 位于 离开 来自 往 回 前往 抵达 到达 来到 住在 出身于 出身 离")
TRANSLITERATION_CUES = words("抵达 到达 前往 位于 之都 来到 去往 离开")

# Characters used to write foreign names, and those ordinary words seldom use.
TRANSLITERATION = (
    "阿埃艾爱安昂奥巴拜班邦贝本比宾波伯布查达戴丹德迪蒂丁东杜多厄恩尔法范菲费芬丰弗伏福富盖甘冈戈格根"
    "古瓜圭哈海汉赫亨胡华惠霍基吉加贾杰金卡凯坎康考柯科克肯库夸奎拉莱兰朗劳勒雷蕾里利莉丽莲林琳隆卢鲁"
    "路伦罗洛马玛迈麦曼梅门蒙米敏摩莫姆穆纳娜奈南内尼妮宁纽努诺欧帕派潘佩彭皮珀普奇契恰乔琼丘萨塞桑瑟"
    "森沙莎珊尚舍申施斯丝苏索塔泰坦汤唐特提图托瓦万威韦维温沃乌武西希锡席夏辛欣休修雅亚扬耶伊尤约泽扎"
    "詹朱兹祖佐冉芙黛娅薇瑞茜露琪娃柯迦缇"
)
DISTINCTIVE = frozenset(
    "尔莉莲丝娅斯塔伦维希姆鲁菲芙蒂黛薇埃奥伊泽兹弗赫蕾梅莎娜妮琳洛罗诺珀萨瑟汉瓦库贝玛雅亚欧拉兰雷费"
    "佩娃露琪坦恩迪杰凯冉缇迦茜"
)
LOANWORDS = frozenset(
    words(
        "沙拉 芝士 布丁 比萨 披萨 尼龙 摩托 拉丁 吉他 迪士尼 巴士 的士 派对 沙龙 卡通 马拉松 奥运 咖喱 "
        "威士忌 白兰地 香槟 伏特加 雪茄 沙丁鱼 吐司 汉堡 曲奇 蛋挞 芒果 柠檬 坦克 雷达 克隆 托福 维他命 "
        "卡路里 马达 马赛克 拷贝 粉丝 欧元 美元 英镑 卢布 吨 伊斯兰 基督 耶稣 佛陀 撒旦 哈哈 嘻嘻 呵呵 "
        "嘿嘿 啦啦 拜拜 吧台"
    )
)

# Traditional forms the rules read as simplified. A name keeps the characters it was read with.
TO_SIMPLIFIED = str.maketrans(
    "蓮爾蘭費倫諾羅維魯薩瑪亞歐貝庫奧澤茲絲婭傑凱漢鐘諸國聖說們會這還麼點過後來時為對動學問門開關"
    "長間無與專業當發現實義頭寫讓認識請謝議記讀變邊進遠運選連遊達錯鎮區縣鄉鄰島嶼灣嶺峽陽陰濟廣東"
    "車馬魚鳥雞龍龜飛風雲電話語詩誰調論講課樂藥醫療線紙級經結給統絕總織終網緊續劇殺戰隊護歡麗獲術"
    "銀鐵錢鋼幹沒嗎個妳從樣應該覺於機幫幾萬歲嚇壞戲氣臉願傷險壓擔憂鬆夠營養圍圖團園場處夢媽爺孫寶"
    "寵將導屬屆層嶽帥帶幣廳張強徑復徵態懷戀戶擁據攝擊擋擾敵數斷晝曉書條極標橋檢歸歷滅滿濕灑災烏熱"
    "燈爭牆狀獨獵獻環產畫畢瘋盡監盤眾睜矯碼礙禮禱離種穩窮競筆築簡糧紀約紅細組繼罷習聯聲聽肅腦腳興"
    "舉舊艦艱藝蘇號蟲衛衝補裝裡製複見規視親觀觸計訂訊討訓許設訪證評詞試詳誤豐貓負財貨貪貫責貴貼買"
    "資賢賣質賽贏趕趙趨蹤躍軍軟輕載輪輸辦辭農違適遺郵醜釋針鈕銷鋒錄鍊鍵鎖鏡閃閉閒閱闆階際隨隱雖雙"
    "雜難靈靜韓頁頂項順須預頓領題顏顧顯飯飲餓館駐騎騙驗驚體髮鬥鬧鮮鳴麥黃齊齒",
    "莲尔兰费伦诺罗维鲁萨玛亚欧贝库奥泽兹丝娅杰凯汉钟诸国圣说们会这还么点过后来时为对动学问门开关"
    "长间无与专业当发现实义头写让认识请谢议记读变边进远运选连游达错镇区县乡邻岛屿湾岭峡阳阴济广东"
    "车马鱼鸟鸡龙龟飞风云电话语诗谁调论讲课乐药医疗线纸级经结给统绝总织终网紧续剧杀战队护欢丽获术"
    "银铁钱钢干没吗个你从样应该觉于机帮几万岁吓坏戏气脸愿伤险压担忧松够营养围图团园场处梦妈爷孙宝"
    "宠将导属届层岳帅带币厅张强径复征态怀恋户拥据摄击挡扰敌数断昼晓书条极标桥检归历灭满湿洒灾乌热"
    "灯争墙状独猎献环产画毕疯尽监盘众睁矫码碍礼祷离种稳穷竞笔筑简粮纪约红细组继罢习联声听肃脑脚兴"
    "举旧舰艰艺苏号虫卫冲补装里制复见规视亲观触计订讯讨训许设访证评词试详误丰猫负财货贪贯责贵贴买"
    "资贤卖质赛赢赶赵趋踪跃军软轻载轮输办辞农违适遗邮丑释针钮销锋录链键锁镜闪闭闲阅板阶际随隐虽双"
    "杂难灵静韩页顶项顺须预顿领题颜顾显饭饮饿馆驻骑骗验惊体发斗闹鲜鸣麦黄齐齿",
)
