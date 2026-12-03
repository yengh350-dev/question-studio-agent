"""Grade-specific quantitative tasks. All quantities and answer keys share a seed."""
from fractions import Fraction
from math import comb
from .curriculum_common import choice, section, table, task

TOPICS = [
    "数的分合·20以内加减·比较数量", "乘法口诀·平均分·分组计数",
    "乘除运算·长方形周长·数据记录", "四则运算·平均数·数量关系",
    "小数乘法·长方体体积·等式", "百分数·比和比例·圆的周长",
    "有理数·一元一次方程·整式", "一次函数·勾股定理·数据分析",
    "二次函数·相似三角形·概率", "集合·函数与模型·统计",
    "等差数列·解析几何·递推", "导数与极值·概率模型·函数综合",
]


def natural(rng, stem, value):
    return choice(rng, stem, value, [value+1, value+2, value-1])


def result(stem, value, work, points=5):
    return task(stem, value, f"写出{work}得 {points-2} 分；结果正确得 2 分。", points)


def solution(stem,value,method):
    return task(stem,value,f"建立关系或作出合理表示得 3 分；完成{method}得 3 分；结论与单位或条件正确得 2 分。",8,lines=4)


def early(grade, rng, mode):
    a, b = rng.randint(3, 6), rng.randint(2, 4)
    if grade == 1:
        oral = [
            task(f"摆出 {a} 枚圆片，再放上 {b} 枚。用一句话说一共有多少枚。", a+b, "摆对两组、正确合并、说出总数，各 1 分。", 3, "practical", 1),
            task(f"从刚才的 {a+b} 枚中拿走 {b} 枚，还剩几枚？", a, "拿走的数量正确、数出剩余数量、口头表达，各 1 分。", 3, "oral", 1),
        ]
        extra = task(f"把 {a+b} 枚分成两堆，说出与刚才不同的一种分法。", f"可分为 1 枚和 {a+b-1} 枚。", "两堆非空、合计正确、分法与原来不同，各 1 分。", 3,"practical",1)
    else:
        oral = [
            task(f"在桌上摆 {b} 排圆片，每排 {a} 枚。说出乘法算式。", f"{a}×{b}={a*b}", "每排数量、排数和乘积各 1 分；两个因数可交换。",3,"practical",1),
            task(f"把 {a*b} 枚圆片平均分给 {a} 人，每人几枚？", b,"逐人轮流分、每人一样多、答案正确各 1 分。",3,"oral",1),
        ]
        extra = task(f"先恢复最初的 {b} 排、每排 {a} 枚，再添上同样的一排。现在有几枚？用两种方法说明。", f"{a*b}+{a}={a*(b+1)}；{b+1}×{a}={a*(b+1)}。", "两种合理方法各 1 分，两种结果一致得 1 分。",3,"practical",1)
    observation = task("不用逐个重数，怎样让同伴看清你的分法？请重新摆一摆并说理由。",
                       "把每一组排齐，组间留下空位，边指边说各组的个数。",
                       "分组边界清楚、数量不变、能解释摆法，各 1 分。",3,"practical",1)
    return [section("动手摆一摆","教师提供圆片或瓶盖，逐项口头发出任务。",oral),
            section("说给同伴听","请同伴根据说明复摆。",[extra,observation] if mode=="mock" else [extra])]


def build(g, rng, mode):
    if g < 3:
        return early(g,rng,mode)
    a, b, k = rng.randint(4,8), rng.randint(2,3), rng.randint(2,5)
    if g == 3:
        basics = [natural(rng,f"{a} 辆模型车，每辆有 4 个车轮。共几个轮子？",4*a),
                  natural(rng,f"{a*b} 支笔装在 {b} 盒里，每盒一样多。每盒几支？",a)]
        model = [solution(f"用一根线围长 {a} 厘米、宽 {b} 厘米的长方形。线至少长多少厘米？",2*(a+b),"两条长与两条宽的和"),
                 solution("如果长度和宽度都增加 1 厘米，周长比原先增加多少厘米？",4,"四条边各增加 1 厘米的推理")]
    elif g == 4:
        basics = [natural(rng,f"计算 {a}×（{k}+{b}）。",a*(k+b)), natural(rng,f"四箱各有 {a*k} 本书，平均分给 {k} 个组。每组几本？",4*a)]
        model = [solution(f"甲队三次各得 {a-1}、{a}、{a+1} 分。平均得分是多少？",a,"总分除以次数的算式"),
                 solution(f"第四次得 {a+4} 分。四次的平均分比原先增加多少？",1,"新平均数与原平均数的差")]
    elif g == 5:
        x = a+0.5
        basics = [choice(rng,f"每米布 {x} 元，买 {b} 米要付多少元？",f"{x*b:g}",[f"{x*b+1:g}",f"{x*b-1:g}",f"{x*b+2:g}"]),
                  natural(rng,f"如果 x + {k} = {a+k}，那么 x 等于多少？",a)]
        model = [solution(f"长方体盒子的内部长 {a} 厘米、宽 {b} 厘米、高 {k} 厘米。容积是多少毫升？",f"{a*b*k} 毫升","长×宽×高及体积单位换算"),
                 solution("只将盒内高度增加 1 厘米，容积增加多少毫升？",f"{a*b} 毫升","底面积与增加高度的乘积")]
    elif g == 6:
        basics = [natural(rng,f"一批有 {20*a} 个零件，其中 25% 是蓝色。蓝色有多少个？",5*a),
                  natural(rng,f"把 {5*a} 根小棒按 2∶3 分，小的一份有多少根？",2*a)]
        model = [solution(f"一个圆形展台直径为 {a} 米，周长是多少？用 π 表示。",f"{a}π 米","周长等于 π 乘直径"),
                 solution(f"现用比例尺 1∶100 画平面图，图上这个圆的半径是多少厘米？",f"{a/2:g} 厘米","实际半径、单位换算与缩放关系")]
    elif g == 7:
        basics = [natural(rng,f"数轴上从 −{a} 向右走 {a+b} 个单位，终点坐标是多少？",b),
                  natural(rng,f"若 {k}x＋{b}＝{k*a+b}，x 的值是多少？",a)]
        model = [solution(f"笔记本每本 {k} 元，文件袋 {b} 元一个。买若干本笔记本和一个文件袋共花 {k*a+b} 元。求笔记本数量。",f"{a} 本",f"方程 {k}x＋{b}＝{k*a+b}"),
                 task(f"若购买的笔记本和文件袋数量都加倍，总价会怎样变化？说明理由。",f"总价为 {2*(k*a+b)} 元。各类别的单价不变，数量同时加倍，两部分费用都加倍。","说明单价不变 2 分，分项费用与数量的关系 3 分，总价变化和理由 3 分。",8)]
    elif g == 8:
        basics = [natural(rng,f"直角三角形两直角边长 {3*k} 和 {4*k}，斜边长多少？",5*k),
                  natural(rng,f"一次函数 y＝{b}x＋{a} 在 x＝{k} 处的函数值是多少？",b*k+a)]
        model = [solution(f"一辆小车从直线轨道的正方向 {a} 米处沿正方向匀速行驶，每秒走 {b} 米。求第 {k} 秒末的位置坐标。",f"{a+b*k} 米","位置函数及代入过程"),
                 solution(f"另一辆小车从零点同时同向出发，每秒走 {b+1} 米。第几秒末追上？",f"第 {a} 秒末","两个位置相等的方程")]
    elif g == 9:
        basics = [natural(rng,f"抛物线 y＝(x−{a})²＋{b} 的最小值是多少？",b),
                  natural(rng,f"相似三角形对应边之比是 1∶{b}，小三角形面积是 {k}，大三角形面积是多少？",b*b*k)]
        model = [solution(f"用总长 {4*a} 米的绳子围矩形。若一边为 x 米，写出面积函数和 x 的范围。",f"S=x({2*a}−x)，0<x<{2*a}","周长约束、面积式及正边长条件"),
                 solution("用配方或几何推理求最大面积，以及实现最大面积的边长。",f"{a*a} 平方米，两边都为 {a} 米",f"S=−(x−{a})²+{a*a}")]
    elif g == 10:
        basics = [natural(rng,f"A={{x∈Z｜0≤x≤{a}}}，B={{x∈Z｜{b}≤x≤{a+2}}}。A∩B 有多少个元素？",a-b+1),
                  natural(rng,f"已知 f(x)＝{b}x²＋{k}，求 f(−2)。",4*b+k)]
        model = [solution(f"某班增订电子资源，方案甲收固定费 {a*10} 元，再按每人 {b} 元计；方案乙每人 {b+2} 元。写出两种总费用函数。",f"A(n)={10*a}+{b}n，B(n)={b+2}n，n 为正整数。","两种费用函数和人数取值范围"),
                 solution("两方案费用相同的订阅人数是多少？何时甲严格更省？",f"相同时 n={5*a}；n>{5*a} 时甲严格更省。","费用相等与不等式的求解")]
    elif g == 11:
        basics = [natural(rng,f"等差数列首项 {a}、公差 {b}。第 {k} 项是多少？",a+(k-1)*b),
                  natural(rng,f"圆 (x−{a})²＋(y＋{b})²＝{k*k} 的半径是多少？",k)]
        model = [solution(f"展架首排 {a} 个位置，此后每排比前一排多 {b} 个。写出第 n 排的位置数。",f"aₙ={a}+(n−1)×{b}","等差递推或通项推导"),
                 solution("从首排至第 8 排一共有多少个位置？",8*a+28*b,"等差数列前八项求和")]
    else:
        basics = [natural(rng,f"函数 f(x)＝x²−{2*a}x＋{k} 取最小值时，x 等于多少？",a),
                  natural(rng,f"从 {a} 个志愿者中不计顺序选两人，共有多少种不同选法？",comb(a,2))]
        model = [solution(f"一块长方形展板两条邻边长分别为 x、{2*a}−x 米。写出面积函数，并用导数说明单调区间。",f"S={2*a}x−x²；在 (0,{a}) 递增，在 ({a},{2*a}) 递减。","定义域、导数及符号分析"),
                 solution(f"生产要求 x 在闭区间 [1,{a-1}]，求最大面积并解释为什么在边界取到。",f"x={a-1} 时取 {a*a-1} 平方米。","限制区间上导数为正的判断与端点代入")]
    if g==3:
        model[0]["stimulus"]={"type":"diagram","shape":"rectangle","title":"长方形示意图（不按比例）",
                              "width_label":f"{a} cm","height_label":f"{b} cm"}
    elif g==8:
        basics[0]["stimulus"]={"type":"diagram","shape":"right_triangle","title":"直角三角形示意图（不按比例）",
                              "width_label":str(4*k),"height_label":str(3*k)}
    base = a*b
    stimulus = table("校园书展 · 进馆记录",["日期","周一","周二","周三"],[["人数",base,base+k,base+2*k]])
    data_items = [result("周二、周三合计多少人次？写出算式。",2*base+3*k,"从同一行读取两数相加")]
    if g >= 7:
        data_items = [result("用 t 表示从周一起经过的天数，周一记为 0。写出符合表中三天记录的一次关系式 N(t)。",f"N(t)={base}+{k}t","从初值和逐日增量建立一次式"),
                      task("周四是否一定符合这个模型？举出一个会改变预测的条件。","未必。三天的观测只能支持这一小段的模式；例如临时停办会使预测偏离。","说明观测时段和外推局限 3 分，给出合理条件 2 分。",5)]
    elif g >= 4:
        data_items.append(result("这三天平均每天有多少人次？",base+k,"三天总和除以 3"))
    else:
        data_items.append(result("周三比周一多多少人次？",2*k,"两天人数相减"))
    sections = [section("概念与运算","每题选择一个答案。",basics),
                section("数据阅读","读表后写出依据。",data_items,stimulus),
                section("建模与解答","保留列式、单位或推理过程。",model)]
    if mode=="mock":
        fills,more = extension(g,rng,a,b,k)
        basics.extend(more)
        sections.insert(1, section("填空与独立计算","填写结果；有单位的量请注明单位。",fills))
    if mode == "practice":
        for sec in sections:
            sec["items"] = sec["items"][:1]
    return sections

def extension(g,rng,a,b,k):
    """Independent short calculations supplement the case-based sections."""
    if g==3:
        raw=[(f"{a}米加{b}分米，合多少分米？",f"{10*a+b} 分米","统一成分米"),
             (f"钟面从上午9时整走到同一天的{9+b}时整，经过多少小时？",f"{b} 小时","结束时间减开始时间"),
             (f"长{a}厘米、宽{b}厘米的长方形，面积是多少？",f"{a*b} 平方厘米","用长乘宽")]
        probes=[(f"计算 {a}×8。",8*a),(f"{a}百加{b}十所得的数是多少？",a*100+b*10)]
    elif g==4:
        raw=[(f"用简便方法计算 25×{4*k}。",100*k,"把因数写成4的倍数"),
             (f"直角被分成 {a*5}° 和另一角，另一角是多少度？",f"{90-a*5}°","用90°减去已知角"),
             (f"{a}千米{b}米合多少米？",f"{a*1000+b} 米","统一单位")]
        probes=[(f"{a}×99＋{a} 等于多少？",100*a),(f"3个数的平均数是 {a}，总和是多少？",3*a)]
    elif g==5:
        raw=[(f"计算 {a}.5×2。",2*a+1,"小数乘法"),
             (f"把 {2*a}/{4*a} 约成最简分数。","1/2","分子分母同除公因数"),
             (f"一个平行四边形底 {a} 厘米，对应高 {k} 厘米，面积是多少？",f"{a*k} 平方厘米","底乘对应高")]
        probes=[(f"{a} 与 {a*3} 的最大公因数是多少？",a),(f"棱长 {b} 厘米的正方体体积是多少立方厘米？",b**3)]
    elif g==6:
        raw=[(f"用百分数表示 {b}/4。",f"{25*b}%","化成分母为100的分数"),
             (f"原价{10*a}元，八折后售价多少元？",f"{8*a} 元","乘折扣率"),
             (f"底面积 {a} 平方厘米、高 {b} 厘米的圆柱体积是多少？",f"{a*b} 立方厘米","底面积乘高")]
        probes=[(f"某数量增加一倍后是 {4*a}，原数是多少？",2*a),(f"甲数是{a*3}、乙数是3，它们的比值是多少？",a)]
    elif g==7:
        raw=[(f"求 |−{a}|＋(−{b})。",a-b,"求绝对值再作有理数加法"),
             (f"合并同类项：{a}x＋{b}x−x。",f"{a+b-1}x","合并同类项系数"),
             (f"两角互补，其中一个角为 {a*10}°，求另一个角。",f"{180-a*10}°","互补角和为180°")]
        probes=[(f"把括号展开，{b}(x＋{a}) 的常数项是多少？",a*b),(f"数轴上 −{b} 与 {a} 两点的距离是多少？",a+b)]
    elif g==8:
        raw=[(f"化简 √{a*a*b*b}。",a*b,"识别非负平方根"),
             (f"一次函数 y={b}x−{a} 的图像与 y 轴交点的纵坐标是多少？",-a,"令横坐标为0"),
             (f"数据 {a-1}、{a}、{a+4} 的中位数是多少？",a,"排序后取中间数")]
        probes=[(f"等腰三角形顶角为 {a*10}°，一个底角是多少度？",(180-a*10)//2),(f"式子（x＋{a}）（x−{a}）的常数项是多少？",-a*a)]
    elif g==9:
        raw=[(f"在1到{2*a}的整数中等可能地抽一个，抽到偶数的概率是多少？","1/2","等可能结果计数"),
             (f"已知直角三角形一锐角的对边长为 {3*b}，斜边长为 {5*b}，求这个角的正弦。","3/5","对边除以斜边"),
             (f"求方程 (x−{a})(x＋{b})=0 的全部实数根。",f"{a} 和 −{b}","各因式分别为零")]
        probes=[(f"函数 y={a}/x 在 x=1 时，y 的值是多少？",a),(f"半径{b}的圆面积是 π 的多少倍？",b*b)]
    elif g==10:
        raw=[(f"若 f(x)=2的x次方，求 f({b})。",2**b,"代入指数函数"),
             (f"计算 log₂({2**k})。",k,"利用对数定义"),
             (f"某扇形半径 {a}，圆心角 π/2 弧度。求弧长。",f"{a//2}π" if a%2==0 else f"{a}π/2","弧长等于半径乘弧度数")]
        probes=[(f"方程 |x|={a} 有几个不同实根？",2),(f"向量 ({a},0) 与 (1,{b}) 的数量积是多少？",a)]
    elif g==11:
        raw=[(f"等比数列首项 {a}，公比2。第三项是多少？",4*a,"等比数列通项"),
             (f"直线经过 (0,{b}) 和 (2,{b+2*a})，斜率是多少？",a,"纵坐标增量除以横坐标增量"),
             (f"椭圆 x²/{a*a}＋y²/{b*b}=1 的长轴长是多少？",2*a,"由分母确定长半轴后乘2")]
        probes=[(f"数列 aₙ={b}n＋{a} 的公差是多少？",b),(f"经过圆心的弦长为 {2*a}，半径是多少？",a)]
    else:
        raw=[(f"若 f(x)=x³，求 f′({b})。",3*b*b,"求导后代入"),
             (f"袋中有{a}个白球、{a}个黑球，每次等可能地随机取一个球，不放回地取两次。两球均白的概率是多少？",str(Fraction(a-1,2*(2*a-1))),"分步相乘并更新第二次分母"),
             (f"在区间 [0,{b}] 上计算函数 f(x)=x² 的平均变化率。",b,"函数值增量除以自变量增量")]
        probes=[(f"彼此独立的两次抛硬币试验，每次正面概率1/2。等可能基本结果有几种？",4),(f"在点 ({a}, {a*a}) 处，抛物线 y=x² 的切线斜率是多少？",2*a)]
    return [result(prompt,answer,reason,4) for prompt,answer,reason in raw], [natural(rng,prompt,answer) for prompt,answer in probes]
