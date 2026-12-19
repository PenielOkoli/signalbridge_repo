"""Offline 30-day scenario. No provider clients, secrets or market data."""
from dataclasses import dataclass
from decimal import Decimal
import re

# Integer nanodollars per token, standard short context and peak uncached.
USD = 10**9
TARGET = 10 * USD
CEILING = 15 * USD


@dataclass(frozen=True)
class Model:
    name: str
    role: str
    provider: str
    incoming: int
    outgoing: int
    calls: int
    cap: int


MODELS = (
    Model("GPT-6 Luna", "Screen new evidence", "OpenAI", 100, 500, 100, 3),
    Model("GPT-6.1 Terra", "Develop a thesis", "OpenAI", 1000, 5000, 15, 4),
    Model("DeepSeek V4 Pro", "Challenge the thesis", "DeepSeek", 1320, 3960, 10, 3),
    Model("GPT-6.2 Sol", "Resolve conflicts", "OpenAI", 2000, 10000, 3, 2),
    Model("GPT-6.3 Astra", "Review exceptional cases", "OpenAI", 8000, 40000, 1, 3),
)
FIELDS = (("openai", "OpenAI allowance ($)", 5, 0, 15),
          ("deepseek", "DeepSeek allowance ($)", 0, 0, 15),
          ("budget", "Combined monthly limit ($)", 10, 1, 15),
          ("inputs", "Input tokens per call", 3000, 1, 32000),
          ("outputs", "Billable output tokens per call", 700, 1, 8192),
          ("duplicates", "Repeated requests (%)", 0, 0, 100)) + tuple(
              (f"n{i}", m.name + " calls per day", m.calls, 0, 200)
              for i, m in enumerate(MODELS))


def money(value):
    return format(Decimal(value) / USD, ".4f")


def forecast(pairs=()):
    args = {k: default for k, _, default, _, _ in FIELDS}
    limits = {k: (lo, hi) for k, _, _, lo, hi in FIELDS}
    seen = set()
    for k, v in pairs:
        if k in seen or k not in limits or not re.fullmatch('[0-9]{1,5}', v):
            raise ValueError
        seen.add(k)
        lo, hi = limits[k]
        if not lo <= int(v) <= hi:
            raise ValueError
        args[k] = int(v)
    budget = min(CEILING, args['budget'] * USD)
    remaining = {p: args[p.lower()] * USD for p in ('OpenAI', 'DeepSeek')}
    prices = [m.incoming * args['inputs'] + m.outgoing * args['outputs'] for m in MODELS]
    daily = [args[f'n{i}'] for i in range(len(MODELS))]
    spent = [0] * len(MODELS)
    blocked = [0] * len(MODELS)
    reasons = [set() for m in MODELS]
    total = skipped = requested = 0
    first = None
    for day in range(1, 31):
        for i, m in enumerate(MODELS):
            repeats = daily[i] * args['duplicates'] // 100
            skipped += repeats
            count = daily[i] - repeats
            price = prices[i]
            requested += count * price
            room = {'monthly limit': budget - total,
                    'provider allowance': remaining[m.provider],
                    'model limit': m.cap * USD - spent[i]}
            allowed = min(count, min(room.values()) // price)
            if allowed < count:
                first = first or day
                blocked[i] += count - allowed
                reasons[i].update(k for k, v in room.items() if v // price == allowed)
            charge = allowed * price
            spent[i] += charge
            remaining[m.provider] -= charge
            total += charge
    rows = [(m, spent[i] // prices[i], blocked[i], money(spent[i]),
             ', '.join(sorted(reasons[i]))) for i, m in enumerate(MODELS)]
    return dict(fields=FIELDS, args=args, rows=rows, first=first, blocked=sum(blocked),
                skipped=skipped, requested=money(requested), projected=money(total),
                unused=money(budget-total), over=requested > TARGET,
                providers={k: money(args[k.lower()]*USD-v) for k,v in remaining.items()})


if __name__ == '__main__':
    for label, params in [('Initial', []), ('Funded example', [('openai','8'),('deepseek','3')])]:
        p = forecast(params)
        print(label, 'simulation only', p['projected'], 'USD, blocked requests', p['blocked'])
