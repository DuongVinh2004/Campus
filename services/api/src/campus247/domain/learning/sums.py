"""Sums written out in a model's text, worked out again: "1.200 × 12 % = 154" is seen to be wrong. Only a plain chain of numbers right before
the equality is judged; whatever may mean something else (a letter, a function, a power, another unit of time, binary digits) is left alone."""
from __future__ import annotations

import ast
import itertools
import math
import operator
import re

_NUMBER = r"\d+(?:[.,\s]\d{3})*(?!\d)(?:[.,]\d+)?\s*%?"
_UNIT = r"(?:\s*[^\W\d_]+(?:/[^\W\d_]+[²³\d]?)?[²³\d]?){0,2}"
_SIGNS = {"×": "*", "·": "*", "*": "*", "của": "*", "nhân": "*", "÷": "/", "/": "/", ":": "/", "chia": "/", "chia cho": "/", "+": "+", "cộng": "+", "-": "-", "−": "-", "trừ": "-"}
_SIGN = r"\s*(?:[×·*÷/+−-]|(?<=[\d%)\s]):|(?<=\s)(?:của|nhân|chia(?:\s+cho)?|cộng|trừ)(?=\s))\s*"
_CHAIN = re.compile(rf"[(\[]*{_NUMBER}{_UNIT}\s*[)\]]*(?:{_SIGN}[(\[]*{_NUMBER}{_UNIT}\s*[)\]]*)+(?=\s*(?:[=≈]|(?<=\s)(?:được|bằng|là)\s)\s*$)")
_PART = re.compile(rf"(?P<number>{_NUMBER})|(?P<sign>{_SIGN})|(?P<bracket>[()\[\]])|(?P<unit>[^\W\d_]+(?:/[^\W\d_]+[²³\d]?)?[²³\d]?)|\s+")
_LETTERS = frozenset("mhsglNAVWJ")   # units of one letter; any other letter is a quantity nobody told the value of
_FUNCTION = re.compile(r"(?:sin|cos|tan|cot|log|ln|lg|exp|max|min|căn|căn bậc hai|bình phương|logarit)\s*$", re.IGNORECASE)
_NAMED = re.compile(rf"(?:(?<![^\W\d_])(?P<name>log|lg|ln|√)(?:_?(?P<base>2|10)(?=\s*\())?\s*(?:\(\s*(?P<of>{_NUMBER})\s*\)|(?<=√)(?P<root>{_NUMBER}))|(?<![\w.,])(?P<whole>\d{{1,2}})\s*!)\s*[=≈]\s*$")
_GOES_ON = re.compile(r"(?:[\d_²³)\]}×·*^+÷/√−-]|(?<=[\d%)\]\s]):|(?<![^\W\d_])(?:[^\W\d_]|của|nhân|chia|cho|cộng|trừ))\s*$", re.IGNORECASE)   # a sum before it, not a word such as "có"
_LOGS = {"lg": (10.0,), "ln": (math.e,), "log": (2.0, math.e, 10.0)}   # "log" alone is written for all three
_TIME = re.compile(r"\s*(giờ|phút|giây|ngày|tuần|tháng|năm|quý|h|độ|rad|°|')(?!\w)")
_TWO_WAYS = re.compile(r"\d{1,3}[.,]\d{3}")
_MORE = re.compile(r"\s*(?:[×·*^+÷/:²³!]|[−-]\s*\d|\(?\s*dư\b)")
_MEASURE = re.compile(r"(?<![^\W\d_])(?!(?:triệu|tỷ|tỉ|nghìn|ngàn|đồng|đ|vnd|usd|của|nhân|chia|cho|cộng|trừ|được|bằng|là)(?!\w))[^\W\d_]", re.IGNORECASE)
_WORK = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def _read(token: str, grouped: bool = True) -> tuple[float, int]:
    """The value of a written number and its decimals; "3,375" is 3375 when `grouped`, else 3,375."""
    token = re.sub(r"\s", "", token)
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", token) and (grouped or not _TWO_WAYS.fullmatch(token)):
        return float(re.sub(r"[.,]", "", token)), 0
    whole, _, rest = token.replace(",", ".").rpartition(".")
    return (float(f"{whole.replace('.', '')}.{rest}"), len(rest)) if whole else (float(rest), 0)


def _worth(node: ast.expr) -> float:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.BinOp):
        return _WORK[type(node.op)](_worth(node.left), _worth(node.right))
    raise ValueError("not a sum")


def _named(before: str) -> list[float]:
    """The same for one function of one number: "5! =", "log(100) =", "√144 ="."""
    found = _NAMED.search(before)
    if found is None or _GOES_ON.search(before[:found.start()]) or _FUNCTION.search(before[:found.start()]):
        return []
    if found["whole"]:
        return [float(math.factorial(int(found["whole"])))]
    written = (found["of"] or found["root"]).strip()
    if "%" in written or (found["name"] == "√" and found["base"]):
        return []
    numbers = [_read(written, grouped)[0] for grouped in ((True, False) if _TWO_WAYS.fullmatch(written) else (True,))]
    if found["name"] == "√":
        return [math.sqrt(number) for number in numbers]
    return [math.log(number, base) for number in numbers if number > 0 for base in ((float(found["base"]),) if found["base"] else _LOGS[found["name"]])]


def _expected(before: str) -> list[float]:
    """What the chain that ends `before` comes to, in each way its numbers can be read; nothing when it is not one that can be judged."""
    chain = _CHAIN.search(before)
    if chain is None:
        return _named(before)
    if len(chain.group()) > 200:
        return []
    lead = before[:chain.start()]
    if re.search(r"[\w²³]$|[×·*^+÷/−√!)}\]|-]\s*$", lead) or _FUNCTION.search(lead):
        return []
    text, terms, shares, numbers, values = "", "", 0, [], []
    for part in _PART.finditer(chain.group()):
        if part["number"]:
            digits = part["number"].rstrip("% ")
            share = "%" in part["number"]
            numbers.append(digits)
            values.append([_read(digits, grouped)[0] / (100 if share else 1) for grouped in ((True, False) if _TWO_WAYS.fullmatch(digits) else (True,))])
            shares += share
            text += "{}"
            terms += "%" if share else "1" if digits.strip() == "1" else "n"
        elif part["sign"]:
            sign = _SIGNS[" ".join(part["sign"].split())]
            text += sign
            terms += sign
        elif part["bracket"]:
            text += "(" if part["bracket"] in "([" else ")"
        elif part["unit"] and len(part["unit"]) == 1 and part["unit"] not in _LETTERS:
            return []
    if terms in {"n+%", "n-%"}:   # "1.200 + 10 % = 1.320"; also "15 + 5 % = 20 %" and "0,5 + 30 % = 0,8"
        sign = 1 if "+" in terms else -1
        return [worth for whole in values[0] for share in values[1] for worth in (whole * (1 + sign * share), whole / 100 + sign * share, whole + sign * share if whole <= 1 else whole * (1 + sign * share))]
    if len(numbers) < 2 or len(numbers) > 8 or set("".join(numbers)) <= {"0", "1"} or (0 < shares < len(numbers) and re.search(r"(?<!1)[+-]%(?![*/])|^%[+-]", terms)):
        return []   # "1.200 + 10 %" speaks of ten percent of what stands before; "1 + 10 %" is a factor
    while text.startswith("(") and text.count("(") > text.count(")"):
        text = text[1:]
    try:
        return [_worth(ast.parse(text.format(*map(repr, reading)), mode="eval").body) for reading in itertools.product(*values)]
    except (SyntaxError, ValueError, KeyError, ZeroDivisionError, OverflowError, RecursionError):
        return []


def settled(before: str) -> bool:
    """Whether the sum that ends `before` can be worked out, so that its result needs no other source however large it is: "10! ="."""
    return bool(_expected(before))


def disagrees(before: str, token: str, after: str) -> bool:
    """Whether the number `token`, written after `before` as its result, is not what the sum there comes to. Thousands beside units are let
    through, and any power of ten where a measure changes (m2 into dm2). A percentage of bare numbers has no thousands to leave out."""
    if _MORE.match(re.sub(r"^\s*%", "", after)):
        return False
    unit = _TIME.match(after)
    if unit and unit[1] not in before:
        return False
    readings = [_read(token, grouped) for grouped in ((True, False) if _TWO_WAYS.fullmatch(token) else (True,))]   # "1,326" is 1326 or 1,326
    if re.match(r"\s*%", after):
        readings = [(said / 100, places + 2) for said, places in readings]
    chain = _CHAIN.search(before)
    measured = bool(chain and _MEASURE.search(chain.group()) and _MEASURE.match(after.lstrip()))
    bare = bool(chain and "%" in after[:2] and not re.search(r"[^\W\d_]", chain.group()))
    worths = _expected(before) + ([worth / 100 for worth in _expected(before)] if "%" in after[:2] else [])   # "36 : 45 × 100 = 80 %"
    steps = 1 if measured else 0 if bare else 3
    return bool(worths) and all(math.isfinite(worth) and _far(abs(worth), said, places, steps) for worth in worths for said, places in readings)


def _far(worth: float, said: float, places: int, steps: int) -> bool:
    if abs(worth - said) < 10.0 ** -places - 1e-9 or abs(worth - said) <= .01 * said:   # rounded, up or down
        return False
    if not said or not worth or not steps:
        return True
    ratio = worth / said
    power = round(math.log10(ratio))
    return power % steps != 0 or abs(ratio / 10 ** power - 1) > .01
