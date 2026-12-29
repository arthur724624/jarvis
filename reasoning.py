"""Bounded, deterministic tools. Never execute user or model code."""
import ast
import math
import re
from fractions import Fraction


def needs_review(text):
    return len(text) >= 150 or bool(re.search(
        r'分析|推理|证明|比较|对比|为什么|如何|设计|规划|计划|安排|排程|工期|逻辑|复杂|优化|解题|推导|算法|代码|编程|调试|报错|方程|数学|概率|计算|检查|验证|评估|总结|论证|'
        r'\b(?:analy[sz]e|derive|debug|prove|reasoning|compare|explain|optimi[sz]e|plan|schedule|solve|review|implement|algorithm|code|assignment|python|calculate|proof)\b',
        text, re.I))


def arithmetic(text):
    """Parse only small rational expressions or polynomials, without eval/sympify."""
    expr = re.sub(r'^(?:请|帮我|请帮我)?(?:计算|算一下|解方程|求解|化简|calculate|solve)\s*[:：]?\s*', '', text, flags=re.I)
    expr = re.sub(r'(?:等于多少|是多少|的值|[?？。])+$', '', expr).strip().rstrip('=').strip()
    expr = expr.translate(str.maketrans('×÷−（）＝X', '*/-()=x')).replace('^', '**')
    if not re.fullmatch(r'[\d\s.x=+*/()-]{1,160}', expr) or not re.search(r'\d', expr):
        return
    if not any(op in expr for op in '+*/=') and not re.search(r'\d\s*-\s*\d', expr):
        return
    if re.fullmatch(r'\d{4}-\d{1,2}-\d{1,2}', expr):
        return
    if '=' in expr and ('x' not in expr or expr.count('=') != 1):
        return
    if re.search(r'\d{14,}|//', expr):
        raise ValueError('仅支持小数、分数和最多 13 位的整数。')
    expr = re.sub(r'(?<=\d)(?=x|\()', '*', expr)
    try:
        trees = [ast.parse(s.strip(), mode='eval').body for s in expr.split('=')]
    except SyntaxError:
        return
    if sum(len(list(ast.walk(t))) for t in trees) > 75:
        raise ValueError('算式过长，请分步计算。')
    number = Fraction
    if 'x' in expr:
        # Only algebra needs the library: loading it takes seconds after every start.
        import sympy as sp
        x = sp.Symbol('x', real=True)
        number = sp.Rational

    def parse(n):
        """The value, the same value as a plain pair of integers for the check, and the degree in x."""
        if isinstance(n, ast.Constant) and type(n.value) in (int, float):
            if not math.isfinite(n.value):
                raise ValueError('数字过大。')
            v = Fraction(str(n.value))
            return number(v.numerator, v.denominator), (v.numerator, v.denominator), 0
        if isinstance(n, ast.Name) and n.id == 'x':
            return x, None, 1
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            a, b, deg = parse(n.operand)
            sign = -1 if isinstance(n.op, ast.USub) else 1
            return sign*a, None if b is None else (sign*b[0], b[1]), deg
        if not isinstance(n, ast.BinOp):
            raise ValueError('不支持此算式。')
        a, u, da = parse(n.left)
        b, v, db = parse(n.right)
        if isinstance(n.op, ast.Pow):
            if not isinstance(n.right, ast.Constant) or v[1] != 1 or not 0 <= v[0] <= 12 or da*v[0] > 4:
                raise ValueError('仅支持 0 到 12 的整数次幂，含 x 的多项式最高四次。')
            power = v[0]
            result, check, deg = a**power, None if u is None else (u[0]**power, u[1]**power), da*power
        else:
            if isinstance(n.op, ast.Div) and (db or b == 0):
                raise ValueError('分母不能为零，暂不支持分母含 x。')
            ops = {ast.Add: (lambda p,q:p+q, lambda p,q:(p[0]*q[1]+q[0]*p[1], p[1]*q[1])),
                   ast.Sub: (lambda p,q:p-q, lambda p,q:(p[0]*q[1]-q[0]*p[1], p[1]*q[1])),
                   ast.Mult: (lambda p,q:p*q, lambda p,q:(p[0]*q[0], p[1]*q[1])),
                   ast.Div: (lambda p,q:p/q, lambda p,q:(p[0]*q[1], p[1]*q[0]))}
            if type(n.op) not in ops:
                raise ValueError('不支持此运算。')
            op, pair = ops[type(n.op)]
            deg = da+db if isinstance(n.op, ast.Mult) else max(da, db)
            if deg > 4:
                raise ValueError('多项式最高四次。')
            result, check = op(a, b), None if u is None or v is None else pair(u, v)
        # The pair is never reduced, so it has its own limit.
        if len(str(result)) > 300 or check and max(map(int.bit_length, check)) > 20000:
            raise ValueError('中间结果过大。')
        return result, check, deg

    a, check, degree = parse(trees[0])
    if len(trees) == 1:
        if degree:
            expanded = sp.expand(a)
            if sp.expand(expanded-a) != 0:
                raise ValueError('未通过多项式验算。')
            return '代数化简', str(expanded).replace('**', '^')
        if check is None or a.numerator*check[1] != check[0]*a.denominator:
            raise ValueError('两种计算结果不一致。')
        return '双重验算', f'{expr.replace("**","^")} = {a}' + (f' ≈ {float(a):.10g}' if a.denominator != 1 else '')
    b = parse(trees[1])[0]
    poly = sp.Poly(a-b, x)
    if poly.degree() > 2:
        raise ValueError('目前仅求解一元一次和二次实数方程。')
    if poly.is_zero:
        return '方程化简', '等式对所有实数 x 成立。'
    roots = sp.solve(poly.as_expr(), x)
    if not roots:
        return '实数方程', '没有实数解。'
    if not all(sp.simplify(a.subs(x, r) - b.subs(x, r)) == 0 for r in roots):
        raise ValueError('代入原方程后结果不一致。')
    return '代入验算', ' 或 '.join(f'x = {r}' for r in roots) + '。已代回原方程，两边相等。'


WAITS = r'(?:且|并)?(?:必须|需|需要)?等(?:待)?[ A-Z和与、]+(?:都|全部)?完成(?:后)?(?:(?:才|再)?(?:能|可以)?开始)?'
# A request for the result. Every other clause may be a condition.
ASKS = ('(?:请|帮我|问|求|并|那么|给出|说明|列出|计算|算出|算一下|算|告诉我|写出|整个|全部|所有|总|最短|最快|最少|最小|的|工作|任务|项目|工期|排程|排班|调度|安排|'
        '需要|需|多久|多少|多长|几|个|小时|时间|做完|完成|能|可以|是|为|要|和|与|过程|步骤|方案|怎么|如何|吗|呢|用一句话|回答|只|即可|结果|答案)+')


def schedule(text):
    """Recognise single-worker nonpreemptive jobs. Enumerate feasible start orders."""
    if not re.search('工期|排程|排班|调度', text):
        return
    match = re.search(r'(?<![\d一二两三四五六七八九十百])([1-4一二两三四])\s*(?:名|个)?工人', text)
    if not match:
        return
    workers = int(match[1].translate(str.maketrans('一二两三四','12234')))
    parts = list(re.finditer(r'\b([A-Z])\s*(?:耗时|需要|需|用|[:：])\s*(\d+)\s*小时', text))
    if len(parts) < 2:
        return
    if len(parts)>8 or re.search(r'休息|换班|最早|最晚|截止|必须同时|(?:需要|需)[两二2]人|不能同时|或|每[天日班]', text):
        return
    # The answer claims that all conditions were checked, so a statement that is not understood ends it here.
    if re.search(r'(?<![A-Za-z])[A-Z](?![A-Za-z])|只|不[能会可]|必须|先|[之以]后|才|除|请假|迟到|早退|[上下]午|晚上', text[:parts[0].start()]):
        return
    jobs = {}
    for i, m in enumerate(parts):
        tail = text[m.end():parts[i+1].start() if i+1<len(parts) else len(text)]
        deps = set()
        for clause in map(str.strip, re.split(r'[。；;，,？?！!\n]',tail)):
            if re.fullmatch(WAITS, clause):
                deps |= set(re.findall('[A-Z]', clause))
            elif clause and not re.fullmatch(ASKS, re.sub(r'\s','',clause)):
                return
        if not 1<=int(m[2])<=10000 or m[1] in jobs:
            return
        jobs[m[1]] = (int(m[2]),deps)
    if any(not deps.issubset(jobs) for _,deps in jobs.values()):
        raise ValueError('依赖项中存在未定义的任务。')
    best = math.inf
    plan = []
    visited = 0

    def visit(finish, free, path):
        nonlocal best, plan, visited
        visited += 1
        if visited > 180000:
            raise ValueError('排程组合过多，未能证明最短工期，请减少任务。')
        if len(finish)==len(jobs):
            if max(free)<best:
                best, plan=max(free), path
            return
        for name,(length,deps) in jobs.items():
            if name in finish or not deps.issubset(finish):
                continue
            release=max((finish[d] for d in deps), default=0)
            for i,available in enumerate(free):
                if available in free[:i]:
                    continue
                start=max(available,release)
                end=start+length
                if end>=best:
                    continue
                slots=free.copy()
                slots[i]=end
                visit({**finish,name:end},slots,path+[(i,name,start,end)])

    visit({},[0]*workers,[])
    if not plan:
        raise ValueError('工序依赖形成循环，没有可行的排程。')
    ends = {job:end for _,job,_,end in plan}
    rows=[]
    for i in range(workers):
        prev=0
        spans=[]
        for worker,job,start,end in plan:
            if worker!=i:
                continue
            duration,deps=jobs[job]
            if prev>start or end-start!=duration or any(ends[d]>start for d in deps):
                raise ValueError('排程未通过检查。')
            spans.append(f'{job} {start}–{end}')
            prev=end
        rows.append(f'工人 {i+1}　'+'，'.join(spans or ['空闲']))
    return '排程验算', f'最短工期为 {best} 小时。按每项工作由一人连续完成计算。\n'+'\n'.join(rows)+'\n已检查任务时长、先后依赖和人员冲突。'


def compare_numbers(text):
    number = r'([+-]?\d{1,13}(?:\s*/\s*\d{1,13}|\.\d{1,13})?)'
    match = re.fullmatch(
        rf'(?:请|请帮我|帮我)?(?:用一句话)?(?:比较|对比|compare\s+)?\s*{number}\s*'
        rf'(?:和|与|跟|、|vs\.?|\band\b)\s*{number}\s*'
        r'(?:的?大小|(?:哪个|哪一个|谁)(?:更|比较)?[大小]|哪个数更大)?'
        r'(?:[，,]\s*(?:用一句话回答|只给答案))?[。？?！!]*', text.strip(), re.I)
    if not match or not re.search('比较|对比|大小|哪|谁|compare|vs',text,re.I):
        return
    a,b = (re.sub(r'\s+','',x) for x in match.groups())
    try:
        x,y=Fraction(a),Fraction(b)
    except ZeroDivisionError:
        raise ValueError('分母不能为零。') from None
    common=math.lcm(x.denominator,y.denominator)
    p,q=int(x*common),int(y*common)
    relation='>' if x>y else '<' if x<y else '='
    if (p-q)*x.denominator*y.denominator != common*(x.numerator*y.denominator-y.numerator*x.denominator):
        raise ValueError('比较结果未通过验算。')
    return '通分验算', f'{a} {relation} {b}。通分后为 {p}/{common} 和 {q}/{common}。'


def latest_start(text):
    """One continuous duration ending at one unambiguous wall-clock deadline."""
    if not (re.search(r'截止|最迟|最晚|deadline|finish by|due at',text,re.I) and
            re.search(r'开始|出发|start|leave',text,re.I)):
        return
    import planner
    s=re.sub(r'\s+','',text.lower()).replace('：',':')
    # Another stage without a duration would be left out without a word.
    if re.search(r'大约|左右|至少|最多|同时|休息|分别|每次|每人|暂停|还剩|按顺序|依次|然后|接着|随后|还要|还得|另外|break|about|each|[0-9]\.[0-9]',s):
        return
    num=planner.NUM
    clocks=list(re.finditer(rf'(?P<period>凌晨|上午|中午|下午|傍晚|晚上|早上)?(?P<h>{num})(?::(?P<m>\d{{2}})|点(?P<zh>半|一刻|三刻|{num}分?)?(?!钟)|(?=am|pm))(?P<meridiem>am|pm)?',s))
    if len(clocks)!=1:
        return
    c=clocks[0]
    period=c['period'] or c['meridiem']
    h=planner.number(c['h'])
    m=c['m'] or c['zh'] or ''
    special={'半':30,'一刻':15,'三刻':45}
    minute=special[m] if m in special else planner.number(m.rstrip('分'))
    if minute>=60 or h>=24 or (period and not 1<=h<=12) or (not period and not c['m'] and h<=12):
        return
    if period in ('下午','中午','傍晚','晚上','pm') and h<12:
        h+=12
    if h==12 and period in ('am','早上','上午','凌晨'):
        h=0
    if h==12 and period=='晚上':
        h=24
    rest=s[:c.start()]+' '+s[c.end():]
    durations=re.findall(rf'(?:{num}个?半小时|(?:{num}|半)个?(?:小时(?:半|{num}分钟)?|分钟|刻钟|minutes?|hours?))',rest)
    if len(durations)!=1:
        return
    seconds=planner._duration(durations[0])
    if not seconds or seconds%60 or seconds>86400:
        return
    duration=int(seconds//60)
    end=60*h+minute
    start=end-duration
    def clock(t):
        return ('前一天 ' if t<0 else '')+f'{t%1440//60:02d}:{t%60:02d}'
    return '截止时间复算',f'最迟 {clock(start)} {"出发" if "出发" in s else "开始"}。按连续 {duration} 分钟计算，{clock(start)} 加 {duration} 分钟正好是 {clock(end)}。'


def sequence(text):
    """Work backwards only for explicitly ordered, non-overlapping stages."""
    import planner
    query=re.sub(r'\s+','',text).replace('：',':').replace(',','，').rstrip('。？?')
    m=re.fullmatch(r'(?:按顺序|依次)[：:]?(.+?)，(?:截止|到达|必须在)([01]\d|2[0-3]):([0-5]\d)(?:前)?(?:完成|到达)?，最(?:迟|晚)(?:几点|何时)(开始|出发)',query)
    if not m:
        return
    steps=re.split('，|、|然后|再',m[1])
    if not 2<=len(steps)<=12:
        return
    end=int(m[2])*60+int(m[3])
    point=end
    timeline=[]
    def clock(t):
        return ('前一天 ' if t<0 else '')+f'{t%1440//60:02d}:{t%60:02d}'
    for item in reversed(steps):
        part=re.fullmatch(r'([^0-9零〇一二两三四五六七八九十百半]{1,20})(.+)',item)
        if not part or re.search('同时|并行|或者|至少|大约|左右|至多|超过|不含|每次|重复|约|可选|或',item):
            return
        seconds=planner._duration(part[2])
        if not seconds or seconds%60 or point-seconds//60<end-1440:
            return
        start=point-int(seconds//60)
        timeline.append(f'{clock(start)}–{clock(point)} {part[1]}')
        point=start
    return '分段倒推',f'最迟 {clock(point)} {m[4]}。共 {end-point} 分钟。\n'+'\n'.join(reversed(timeline))


def solve(text):
    if re.search(r'^(?:依次|按顺序).+截止(?:[一二两三四五六七八九十]{1,2}|1[012]|[1-9])点.*最(?:晚|迟)',text):
        return '时间澄清','请指定上午或下午，并确认各段使用同一时区。'
    return sequence(text) or latest_start(text) or compare_numbers(text) or schedule(text) or arithmetic(text)

