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
    import sympy as sp
    x = sp.Symbol('x', real=True)

    def parse(n):
        if isinstance(n, ast.Constant) and type(n.value) in (int, float):
            if not math.isfinite(n.value):
                raise ValueError('数字过大。')
            v = Fraction(str(n.value))
            return sp.Rational(v.numerator, v.denominator), v, 0
        if isinstance(n, ast.Name) and n.id == 'x':
            return x, None, 1
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            a, b, deg = parse(n.operand)
            sign = -1 if isinstance(n.op, ast.USub) else 1
            return sign*a, None if b is None else sign*b, deg
        if not isinstance(n, ast.BinOp):
            raise ValueError('不支持此算式。')
        a, u, da = parse(n.left)
        b, v, db = parse(n.right)
        if isinstance(n.op, ast.Pow):
            if not isinstance(n.right, ast.Constant) or not b.is_Integer or not 0 <= b <= 12 or da*b > 4:
                raise ValueError('仅支持 0 到 12 的整数次幂，含 x 的多项式最高四次。')
            result, check, deg = a**b, None if u is None else u**int(b), da*int(b)
        else:
            if isinstance(n.op, ast.Div) and (db or b == 0):
                raise ValueError('分母不能为零，暂不支持分母含 x。')
            ops = {ast.Add: lambda p,q:p+q, ast.Sub: lambda p,q:p-q,
                   ast.Mult: lambda p,q:p*q, ast.Div: lambda p,q:p/q}
            op = ops.get(type(n.op))
            if op is None:
                raise ValueError('不支持此运算。')
            deg = da+db if isinstance(n.op, ast.Mult) else max(da, db)
            if deg > 4:
                raise ValueError('多项式最高四次。')
            result, check = op(a, b), None if u is None or v is None else op(u, v)
        if len(str(result)) > 300:
            raise ValueError('中间结果过大。')
        return result, check, deg

    a, check, degree = parse(trees[0])
    if len(trees) == 1:
        if degree:
            expanded = sp.expand(a)
            if sp.expand(expanded-a) != 0:
                raise ValueError('未通过多项式验算。')
            return '代数化简', str(expanded).replace('**', '^')
        if check is None or Fraction(int(a.p), int(a.q)) != check:
            raise ValueError('两种计算结果不一致。')
        return '双重验算', f'{expr.replace("**","^")} = {a}' + (f' ≈ {float(check):.10g}' if check.denominator != 1 else '')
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


def schedule(text):
    """Recognise single-worker nonpreemptive jobs. Enumerate feasible start orders."""
    if not re.search('工期|排程|排班|调度', text):
        return
    match = re.search(r'([1-4一二两三四])\s*(?:名|个)?工人', text)
    if not match:
        return
    workers = int(match[1].translate(str.maketrans('一二两三四','12234')))
    parts = list(re.finditer(r'\b([A-Z])\s*(?:耗时|需要|需|用|[:：])\s*(\d+)\s*小时', text))
    if len(parts) < 2:
        return
    if len(parts)>8 or re.search(r'休息|换班|最早|最晚|截止|必须同时|(?:需要|需)[两二2]人|不能同时|或', text):
        return
    jobs = {}
    for i, m in enumerate(parts):
        tail = text[m.end():parts[i+1].start() if i+1<len(parts) else len(text)]
        clause = re.split(r'[。；;，,？?]',tail)[0].strip()
        deps = set(re.findall('[A-Z]', clause))
        if clause and not re.fullmatch(r'(?:且|并)?(?:必须|需|需要)?等(?:待)?[ A-Z和与、]+(?:都|全部)?完成(?:后)?', clause):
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


def solve(text):
    return compare_numbers(text) or schedule(text) or arithmetic(text)

