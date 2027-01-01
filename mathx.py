"""Калькулятор для живой речи: цифры и числа словами («двенадцать плюс двенадцать»), русский и английский, проценты, корни, степени.
Выражение собирается в безопасную строку и считается через ast (без eval)."""
import ast, math, re

_U = {0: "ноль нуль нуля", 1: "один одна одно одну одного одной одному одним одном", 2: "два две двух двум двумя", 3: "три трех трем тремя",
      4: "четыре четырех четырем четырьмя", 5: "пять пяти пятью", 6: "шесть шести шестью", 7: "семь семи семью", 8: "восемь восьми восемью", 9: "девять девяти девятью"}
_T = {10: "десять десяти десятью", 11: "одиннадцать одиннадцати", 12: "двенадцать двенадцати", 13: "тринадцать тринадцати", 14: "четырнадцать четырнадцати",
      15: "пятнадцать пятнадцати", 16: "шестнадцать шестнадцати", 17: "семнадцать семнадцати", 18: "восемнадцать восемнадцати", 19: "девятнадцать девятнадцати"}
_D = {20: "двадцать двадцати", 30: "тридцать тридцати", 40: "сорок сорока", 50: "пятьдесят пятидесяти", 60: "шестьдесят шестидесяти",
      70: "семьдесят семидесяти", 80: "восемьдесят восьмидесяти", 90: "девяносто девяноста"}
_H = {100: "сто ста", 200: "двести двухсот", 300: "триста трехсот", 400: "четыреста четырехсот", 500: "пятьсот пятисот", 600: "шестьсот шестисот",
      700: "семьсот семисот", 800: "восемьсот восьмисот", 900: "девятьсот девятисот"}
RU = {}
for kind, table in (("unit", _U), ("teen", _T), ("ten", _D), ("hund", _H)):
    for v, forms in table.items():
        for f in forms.split():
            RU[f] = (v, kind)
RU_SCALE = {}
for v, forms in ((10 ** 3, "тысяча тысячи тысяч тысячу тысячью"), (10 ** 6, "миллион миллиона миллионов миллионом"), (10 ** 9, "миллиард миллиарда миллиардов")):
    for f in forms.split():
        RU_SCALE[f] = v
EN_U = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
EN_T = {w: 20 + 10 * i for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())}
EN_SCALE = {"thousand": 10 ** 3, "million": 10 ** 6, "billion": 10 ** 9}
HALF = {"полтора": 1.5, "полторы": 1.5}
ORD_POW = {"второй": 2, "третьей": 3, "четвертой": 4, "пятой": 5, "шестой": 6, "седьмой": 7, "восьмой": 8, "девятой": 9, "десятой": 10}
FRAC = {"десятых": 1, "десятая": 1, "сотых": 2, "сотая": 2, "тысячных": 3, "тысячная": 3}

PHRASES = [  # (слова, символ) — длинные раньше
    (("to", "the", "power", "of"), "**"), (("multiplied", "by"), "*"), (("divided", "by"), "/"), (("умножить", "на"), "*"), (("умножь", "на"), "*"),
    (("помножить", "на"), "*"), (("помножь", "на"), "*"), (("разделить", "на"), "/"), (("раздели", "на"), "/"), (("делить", "на"), "/"), (("поделить", "на"), "/"),
    (("в", "степени"), "**"), (("в", "степень"), "**"), (("по", "модулю"), "%"), (("в", "квадрате"), "**2"), (("в", "кубе"), "**3"),
    (("открыть", "скобку"), "("), (("открой", "скобку"), "("), (("закрыть", "скобку"), ")"), (("закрой", "скобку"), ")"),
    (("squared",), "**2"), (("cubed",), "**3"), (("плюс",), "+"), (("минус",), "-"), (("plus",), "+"), (("minus",), "-"), (("times",), "*"), (("mod",), "%"),
    (("умножить",), "*"), (("умножь",), "*"),
]
FUNC_PHRASES = [
    (("квадратный", "корень", "из"), "sqrt"), (("корень", "квадратный", "из"), "sqrt"), (("кубический", "корень", "из"), "cbrt"), (("корень", "кубический", "из"), "cbrt"),
    (("square", "root", "of"), "sqrt"), (("натуральный", "логарифм"), "ln"), (("десятичный", "логарифм"), "log10"), (("корень", "из"), "sqrt"), (("sqrt",), "sqrt"),
    (("логарифм",), "ln"), (("модуль",), "abs"), (("синус",), "sind"), (("косинус",), "cosd"), (("тангенс",), "tand"), (("факториал",), "fact"),
    (("factorial",), "fact"), (("ln",), "ln"), (("lg",), "log10"),
]
LEADS = ["пожалуйста", "сколько будет", "сколько получится", "сколько это будет", "сколько", "чему равно", "чему равен", "чему равна", "посчитай мне", "посчитай", "подсчитай",
         "вычисли", "реши пример", "реши", "пример", "скажи", "а", "calculate", "compute", "solve", "how much is", "what is", "what's", "whats"]
TAILS = ["равно", "равен", "будет", "получится", "please"]
NUM_RE = re.compile(r"^\d+(?:\.\d+)?$")
TOKEN_RE = re.compile(r"\d+(?:[.,]\d+)?|[a-zа-я]+|\*\*|\S")
MAX_LEN = 160


def _fmt_num(v):
    if isinstance(v, float) and v.is_integer() and abs(v) < 1e15:
        v = int(v)
    return str(v) if isinstance(v, int) else repr(round(v, 12))


def _words(toks, i):
    """Число словами с позиции i → (значение, следующая позиция) или None."""
    n = len(toks)
    if i >= n:
        return None
    if toks[i] in HALF:
        return HALF[toks[i]], i + 1
    j, total, cur, state, seen = i, 0, 0, None, False
    while j < n:
        w = toks[j]
        if w in RU_SCALE or w in EN_SCALE:
            total += (cur or 1) * (RU_SCALE.get(w) or EN_SCALE[w]); cur, state, seen = 0, None, True; j += 1; continue
        if w == "hundred" and state in (None, "unit"):
            cur = (cur or 1) * 100; state, seen = "hund", True; j += 1; continue
        if w == "and" and seen and j + 1 < n and (toks[j + 1] in EN_U or toks[j + 1] in EN_T):
            j += 1; continue
        if w in RU:
            v, kind = RU[w]
        elif w in EN_U:
            v, kind = EN_U[w], ("unit" if EN_U[w] < 10 else "teen")
        elif w in EN_T:
            v, kind = EN_T[w], "ten"
        else:
            break
        if kind == "hund" and state in ("hund", "ten", "teen", "unit", "zero"):
            break
        if kind == "ten" and state in ("ten", "teen", "unit", "zero"):
            break
        if kind == "teen" and state in ("teen", "ten", "unit", "zero"):
            break
        if kind == "unit" and (state in ("teen", "unit", "zero") or (state == "ten" and v == 0)):
            break
        if w in ("ноль", "нуль", "нуля", "zero"):
            if seen:
                break
            state = "zero"
        else:
            state = kind
        cur += v; seen = True; j += 1
    return (total + cur, j) if seen and j > i else None


def numberize(toks):
    out, i, n = [], 0, len(toks)
    while i < n:
        t = toks[i]
        r = (float(t.replace(",", ".")) if NUM_RE.match(t.replace(",", ".")) else None, i + 1) if re.match(r"^\d", t) else _words(toks, i)
        if r is None:
            out.append(t); i += 1; continue
        val, j = r
        if j < n and toks[j] in ("целых", "целая", "целое", "целую", "целой"):
            r2 = _words(toks, j + 1) or ((float(toks[j + 1]), j + 2) if j + 1 < n and re.match(r"^\d+$", toks[j + 1]) else None)
            if r2 and r2[1] < n and toks[r2[1]] in FRAC:
                val = val + r2[0] / 10 ** FRAC[toks[r2[1]]]; j = r2[1] + 1
        elif j < n and toks[j] in ("запятая", "точка", "comma", "point") and not (isinstance(val, float) and val != int(val)):
            k, digits = j + 1, ""
            while k < n and toks[k] in ("ноль", "нуль", "zero"):
                digits += "0"; k += 1
            if k < n and re.match(r"^\d+$", toks[k]):
                digits += toks[k]; k += 1
            else:
                r2 = _words(toks, k)
                if r2:
                    digits += str(int(r2[0])); k = r2[1]
            if digits:
                val = float(f"{int(val)}.{digits}"); j = k
        if isinstance(val, float) and val.is_integer() and abs(val) < 1e15:
            val = int(val)
        out.append(_fmt_num(val)); i = j
    return out


def _match(toks, i, table):
    for words, sym in table:
        if tuple(toks[i:i + len(words)]) == words:
            return words, sym
    return None


def phrases(toks):
    out, i = [], 0
    while i < len(toks):
        m = _match(toks, i, FUNC_PHRASES)
        if m:
            out.append("F:" + m[1]); i += len(m[0]); continue
        m = _match(toks, i, PHRASES)
        if m:
            out.append(m[1]); i += len(m[0]); continue
        t = toks[i]
        if t == "в" and i + 2 < len(toks) and toks[i + 1] in ORD_POW and toks[i + 2] == "степени":
            out.append(f"**{ORD_POW[toks[i + 1]]}"); i += 3; continue
        if t in ("процент", "процента", "процентов", "percent"):
            out.append("%P"); i += 1; continue
        if t in ("пи", "pi"):
            out.append("pi"); i += 1; continue
        if t in ("x", "х", "×", "*") or t == "умножить":
            out.append("*"); i += 1; continue
        if t in ("÷", ":", "разделить"):
            out.append("/"); i += 1; continue
        if t == "^":
            out.append("**"); i += 1; continue
        if t == ",":
            out.append(","); i += 1; continue
        out.append(t); i += 1
    return out


A = r"\d+(?:\.\d+)?"
VERB_PATTERNS = [  # (глагол(и), союз, шаблон результата)
    (("раздели", "разделить", "подели", "поделить"), "на", "({a}/{b})"), (("умножь", "умножить", "помножь", "помножить"), "на", "({a}*{b})"),
    (("прибавь", "прибавить", "добавь", "добавить"), "к", "({b}+{a})"), (("вычти", "вычесть", "отними", "отнять"), "из", "({b}-{a})"),
    (("сложи", "сложить", "сумма"), "и", "({a}+{b})"), (("произведение",), "и", "({a}*{b})"), (("разность",), "и", "({a}-{b})"), (("частное",), "и", "({a}/{b})"),
]


def verb_forms(toks):
    out, i = [], 0
    while i < len(toks):
        t = toks[i]
        done = False
        if t == "остаток" and toks[i + 1:i + 3] == ["от", "деления"] and i + 5 < len(toks) + 0 and i + 5 <= len(toks) - 1 + 1:
            a, on, b = toks[i + 3:i + 6] if len(toks[i + 3:i + 6]) == 3 else ("", "", "")
            if NUM_RE.match(a) and on == "на" and NUM_RE.match(b):
                out.append(f"({a}%{b})"); i += 6; continue
        for verbs, conj, tpl in VERB_PATTERNS:
            if t in verbs and i + 3 < len(toks) + 0 and len(toks[i + 1:i + 4]) == 3:
                a, c, b = toks[i + 1:i + 4]
                if NUM_RE.match(a) and c == conj and NUM_RE.match(b):
                    out.append(tpl.format(a=a, b=b)); i += 4; done = True; break
        if not done:
            out.append(t); i += 1
    return out


def build(toks):
    """Токены → (python-выражение, красивая запись). Бросает ValueError, если это не арифметика."""
    toks = ["(" if t == "(" else t for t in toks]
    # проценты: A % от B, A ± B %, A %
    i, out = 0, []
    expand = lambda s: s
    while i < len(toks):
        t = toks[i]
        if t == "%":  # знак процента: «15% от 200» / «50%» или остаток «10 % 3»
            nxt = toks[i + 1] if i + 1 < len(toks) else ""
            toks[i] = "%P" if nxt in ("от", "of") or not NUM_RE.match(nxt) and nxt != "(" else "%"
        i += 1
    res, i = [], 0
    while i < len(toks):
        t = toks[i]
        if t == "%P":
            if not res or not (NUM_RE.match(res[-1]) or res[-1].startswith("(")):
                raise ValueError("percent")
            a = res.pop()
            if i + 2 < len(toks) and toks[i + 1] in ("от", "of") and (NUM_RE.match(toks[i + 2]) or toks[i + 2].startswith("(")):
                res.append(f"({a}/100*{toks[i + 2]})"); i += 3; continue
            if len(res) >= 2 and res[-1] in ("+", "-") and (NUM_RE.match(res[-2]) or res[-2].startswith("(")):
                op, base = res.pop(), res.pop()
                res.append(f"({base}*(1{op}{a}/100))")
            else:
                res.append(f"({a}/100)")
            i += 1; continue
        res.append(t); i += 1
    toks = res
    # функции и постфиксы
    out, i = [], 0

    def atom(k):
        if k >= len(toks):
            raise ValueError("atom")
        t = toks[k]
        if t.startswith("F:"):
            name = t[2:]
            body, k2 = atom(k + 1)
            return f"{name}({body})", k2
        if t in ("-", "+") and k + 1 < len(toks):
            body, k2 = atom(k + 1)
            return f"({t}{body})", k2
        if t == "(":
            depth, k2 = 1, k + 1
            while k2 < len(toks) and depth:
                depth += (toks[k2] == "(") - (toks[k2] == ")"); k2 += 1
            if depth:
                raise ValueError("paren")
            inner, _ = build_inner(toks[k + 1:k2 - 1])
            return f"({inner})", k2
        if NUM_RE.match(t) or t == "pi" or (t.startswith("(") and t.endswith(")")):
            return t, k + 1
        raise ValueError("atom")

    def build_inner(sub):
        return build(sub)
    while i < len(toks):
        t = toks[i]
        if t.startswith("F:") or t == "(":
            if t == "F:fact" and out and (NUM_RE.match(out[-1]) or out[-1].endswith(")")) and (i + 1 >= len(toks) or not (NUM_RE.match(toks[i + 1]) or toks[i + 1] in ("(",) or toks[i + 1].startswith("F:"))):
                out[-1] = f"fact({out[-1]})"; i += 1; continue
            s, i = atom(i); out.append(s); continue
        if t == "!":
            if not out:
                raise ValueError("!")
            out[-1] = f"fact({out[-1]})"; i += 1; continue
        out.append(t); i += 1
    expr = " ".join(out)
    if len(expr) > MAX_LEN:
        raise ValueError("long")
    return expr, expr


FUNCS = {"sqrt": math.sqrt, "cbrt": lambda x: math.copysign(abs(x) ** (1 / 3), x), "abs": abs, "ln": math.log, "log10": math.log10,
         "sind": lambda x: math.sin(math.radians(x)), "cosd": lambda x: math.cos(math.radians(x)), "tand": lambda x: math.tan(math.radians(x)),
         "fact": lambda x: math.factorial(int(x)) if float(x).is_integer() and 0 <= x <= 400 else (_ for _ in ()).throw(ValueError("factorial"))}
BIN = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b, ast.Div: lambda a, b: a / b,
       ast.Mod: lambda a, b: a % b, ast.FloorDiv: lambda a, b: a // b}


def evaluate(expr):
    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return n.value
        if isinstance(n, ast.Name) and n.id == "pi":
            return math.pi
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.UAdd, ast.USub)):
            v = ev(n.operand); return v if isinstance(n.op, ast.UAdd) else -v
        if isinstance(n, ast.BinOp):
            x, y = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow):
                if abs(y) > 1000 or abs(x) > 1e12 or (isinstance(x, int) and isinstance(y, int) and y > 0 and abs(x) > 1 and y * math.log10(abs(x)) > 300):
                    raise OverflowError("too big")
                r = x ** y
                if isinstance(r, complex):
                    raise ValueError("complex")
                return r
            if type(n.op) in BIN:
                return BIN[type(n.op)](x, y)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in FUNCS and len(n.args) == 1 and not n.keywords:
            return FUNCS[n.func.id](ev(n.args[0]))
        raise ValueError("bad node")
    v = ev(ast.parse(expr, mode="eval"))
    if isinstance(v, float):
        if math.isnan(v) or math.isinf(v):
            raise ValueError("nan")
        if v.is_integer() and abs(v) < 1e15:
            return int(v)
        r = float(f"{v:.10g}")
        return int(r) if r.is_integer() and abs(r) < 1e15 else r
    return v


def pretty(expr):
    s = expr
    s = re.sub(r"\((\d+(?:\.\d+)?)\*\(1([+-])(\d+(?:\.\d+)?)/100\)\)", r"\1 \2 \3§", s)
    s = re.sub(r"\((\d+(?:\.\d+)?)/100\*(\(?[^()]*\)?)\)", r"\1§ от \2", s)
    s = re.sub(r"\((\d+(?:\.\d+)?)/100\)", r"\1§", s)
    s = re.sub(r"\bfact\((\d+)\)", r"\1!", s)
    s = re.sub(r"\b(sin|cos|tan)d\(([^()]*)\)", r"\1(\2°)", s)
    s = re.sub(r"\bsqrt\(", "√(", s); s = re.sub(r"\bcbrt\(", "∛(", s)
    s = s.replace("**", "^").replace("*", "×").replace("/", "÷").replace("%", " mod ")
    s = s.replace("§", "%")
    s = re.sub(r"\s*\^\s*", "^", s)
    s = re.sub(r"\s*([×÷+])\s*", r" \1 ", s)
    s = re.sub(r"(?<=[\d)%!°])\s*-\s*(?=[\d(√∛])", " - ", s)
    s = re.sub(r"^\(([^()]*)\)$", r"\1", s.strip())
    s = re.sub(r"(^|[(×÷+\-])\s*-\s+", r"\1-", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def show(v):
    if isinstance(v, int) and abs(v) >= 10 ** 40:
        return f"{float(v):.6e}"
    return str(v)


def to_expr(text):
    """Фраза → (python-выражение, есть_операция, есть_лид). None, если фраза не арифметика."""
    s = text.lower().replace("ё", "е").strip()
    s = s.replace("×", " × ").replace("÷", " ÷ ")
    lead = False
    changed = True
    while changed:
        changed = False
        s = re.sub(r"(?<!\d)!+\s*$", "", s.strip(" ?.,;:=")).strip(" ?.,;:=")
        for ph in LEADS:
            if s.startswith(ph + " ") or s == ph:
                s = s[len(ph):]; lead = changed = True; break
    for ph in TAILS:
        s = re.sub(r"\s+" + ph + r"\s*[?!.]*$", "", s)
    s = re.sub(r"(?<!\d)!+\s*$", "", s.strip(" ?.,;:=")).strip(" ?.,;:=")
    if not s or len(s) > MAX_LEN:
        return None
    if re.search(r"[a-zа-я]{2,}", s) is None and not re.search(r"\d", s):
        return None
    toks = TOKEN_RE.findall(s)
    toks = [t.replace(",", ".") if re.match(r"^\d+,\d+$", t) else t for t in toks]
    if any(len(t) == 1 and t in "=<>[]{}\\|&$#@~`'\"_;" for t in toks):
        return None
    toks = numberize(toks)
    toks = verb_forms(toks)
    toks = phrases(toks)
    ops = {"+", "-", "*", "/", "**", "%", "%P", "!"}
    if any(re.match(r"^[A-Za-zА-Яа-я]", t) and not (t.startswith("F:") or t in ("pi", "от", "of")) for t in toks):
        return None
    has_op = any(t in ops or t.startswith("F:") or t.startswith("**") or t == "!" for t in toks) or any(re.match(r"^\(.+\)$", t) and len(t) > 3 for t in toks)
    # унарный минус/плюс в начале не считается операцией
    bin_op = any((t in ops and k > 0 and toks[k - 1] not in ("(",) and not (t in ("+", "-") and (k == 0 or toks[k - 1] in ops or toks[k - 1] == "("))) or t.startswith("F:") or t.startswith("**") for k, t in enumerate(toks))
    if not toks or not (bin_op or (lead and any(NUM_RE.match(t) for t in toks)) or any(re.match(r"^\(.+\)$", t) and len(t) > 3 for t in toks)):
        return None
    try:
        expr, _ = build(toks)
        ast.parse(expr, mode="eval")
    except (ValueError, SyntaxError, IndexError):
        return None
    return expr, bin_op, lead


def detect(text):
    r = to_expr(text)
    return r[0] if r else None


def calc(text):
    """«двенадцать плюс двенадцать» → ('12 + 12', 24). Бросает ValueError / ZeroDivisionError / OverflowError."""
    r = to_expr(text)
    if not r:
        raise ValueError("not math")
    return pretty(r[0]), evaluate(r[0])


def speak(reply):
    """«12 + 12 = 24» → «12 плюс 12 равно 24» для озвучки."""
    t = reply
    for a, b in ((" + ", " плюс "), (" - ", " минус "), (" × ", " умножить на "), (" ÷ ", " разделить на "), ("^", " в степени "), (" mod ", " по модулю "),
                 ("=", " равно "), ("√", "корень из "), ("∛", "кубический корень из ")):
        t = t.replace(a, b)
    t = re.sub(r"(?<![\w)])-(?=\d)", "минус ", t)
    t = re.sub(r"(\d)\.(\d)", r"\1 запятая \2", t)
    return re.sub(r"\s+", " ", t).strip()
