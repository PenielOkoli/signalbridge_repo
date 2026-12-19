"""Offline hypothetical linear USDT contracts. All financial inputs are decimal strings."""
from fractions import Fraction as F
import json
import re
from .config import RISK_LIMITS

LIMIT = {key: F(value)/100 for key, _, value in RISK_LIMITS}


def amount(value):
    if not isinstance(value, str) or not re.fullmatch(r'[0-9]{1,16}(?:\.[0-9]{1,16})?', value):
        raise ValueError('Expected unsigned plain decimal strings')
    return F(value)


def display(x):
    # Every output here is a product or sum of finite decimals.
    whole, rem = divmod(x.numerator, x.denominator)
    digits = ''
    while rem:
        digit, rem = divmod(rem * 10, x.denominator)
        digits += str(digit)
    return str(whole) + ('.' + digits if digits else '')


def preview(*, side, tier, equity, peak, available, open_risk, daily_loss,
            weekly_loss, entry, stop, tick, contract_size, step, minimum,
            min_notional, fee_bps, slip_bps, funding_bps):
    """Losses use positive USD magnitudes. Funding is total adverse carry on entry.
    Reserve existing open risk across all limits. Cap gross new exposure at free cash.
    """
    if side not in ('long', 'short') or tier not in ('core_asset', 'small_cap'):
        raise ValueError('Unknown side or risk tier')
    eq, high, cash, used, day, week, price, trigger, tick, size, step, minimum, floor, fee, slip, carry = map(
        amount, (equity, peak, available, open_risk, daily_loss, weekly_loss,
                 entry, stop, tick, contract_size, step, minimum, min_notional,
                 fee_bps, slip_bps, funding_bps))
    if min(eq, price, trigger, tick, size, step, minimum) <= 0 or high < eq or cash > eq:
        raise ValueError('Invalid account or instrument values')
    if price % tick or trigger % tick or max(fee, slip, carry) >= 10000:
        raise ValueError('Off-tick price or invalid basis points')
    sign = 1 if side == 'long' else -1
    if sign * (price - trigger) <= 0:
        raise ValueError('Stop must be on the loss side')
    draw = high - eq
    for key in ('suspension_drawdown', 'review_drawdown'):
        if draw >= high * LIMIT[key]:
            return dict(state='blocked', reason=key)
    caps = {tier: eq * LIMIT[tier],
            'combined_open': eq * LIMIT['combined_open'] - used,
            'daily_loss': eq * LIMIT['daily_loss'] - day - used,
            'weekly_loss': eq * LIMIT['weekly_loss'] - week - used,
            'review_drawdown': high * LIMIT['review_drawdown'] - draw - used}
    bound = min(caps, key=caps.get)
    budget = caps[bound]
    if budget <= 0:
        return dict(state='blocked', reason=bound)
    def fill(p, direction):
        raw = p * (1 + direction * slip / 10000)
        return -direction * ((-direction * raw) // tick) * tick
    buy_in, exit_at = fill(price, sign), fill(trigger, -sign)
    if min(buy_in, exit_at) <= 0:
        raise ValueError('Invalid simulated fill')
    fees = (buy_in + exit_at) * fee / 10000
    funding = buy_in * carry / 10000
    loss = sign * (buy_in - exit_at) + fees + funding
    count = min(budget // (loss * size * step),
                cash // ((buy_in + fees + funding) * size * step)) * step
    qty = count * size
    if count < minimum or min(price, buy_in) * qty < floor:
        return dict(state='blocked', reason='below_contract_minimum')
    return dict(state='preview_only', risk_limit=bound, budget=display(budget),
                contracts=display(count), base_units=display(qty),
                entry_fill=display(buy_in), stop_fill=display(exit_at),
                notional=display(qty * buy_in), fees=display(qty * fees),
                funding=display(qty * funding), modeled_loss=display(qty * loss))


EXAMPLE = dict(side='long', tier='core_asset', equity='100', peak='100',
               available='100', open_risk='0', daily_loss='0', weekly_loss='0',
               entry='100', stop='98', tick='0.01', contract_size='0.01', step='1',
               minimum='1', min_notional='5', fee_bps='5', slip_bps='5', funding_bps='1')

if __name__ == '__main__':
    print('Synthetic paper example only')
    print(json.dumps(preview(**EXAMPLE), indent=2))
