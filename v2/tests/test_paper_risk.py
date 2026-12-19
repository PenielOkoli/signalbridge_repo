import sys
import unittest
from pathlib import Path
from decimal import Decimal as D
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from signalbridge_v2.paper_risk import preview, EXAMPLE


def run_case(**changes):
    return preview(**(EXAMPLE | changes))


class RiskTests(unittest.TestCase):
    def test_costs(self):
        x = run_case()
        self.assertEqual(x['contracts'], '22')
        self.assertEqual(x['modeled_loss'], '0.4859811')
        self.assertEqual(run_case(fee_bps='0', slip_bps='0', funding_bps='0')['contracts'], '25')

    def test_small(self):
        self.assertEqual(run_case(tier='small_cap')['budget'], '0.25')

    def test_short(self):
        x = run_case(side='short', stop='102')
        self.assertEqual((x['entry_fill'], x['stop_fill']), ('99.95', '102.06'))

    def test_limits(self):
        for field, value in [('daily_loss','1.5'), ('weekly_loss','3'), ('open_risk','1')]:
            self.assertEqual(run_case(**{field:value})['state'], 'blocked')
        self.assertEqual(run_case(open_risk='0.7', daily_loss='0.65')['budget'], '0.15')

    def test_drawdown(self):
        for eq, key in [('95','review_drawdown'), ('90','suspension_drawdown')]:
            self.assertEqual(run_case(equity=eq, available=eq)['reason'], key)

    def test_minimum(self):
        for update in [dict(minimum='23'),dict(min_notional='24'),dict(available='0')]:
            self.assertEqual(run_case(**update)['state'], 'blocked')

    def test_invalid(self):
        for update in [dict(entry='NaN'),dict(stop='100'),dict(step='0'),
                       dict(entry='100.001'),dict(fee_bps=-1),dict(side='buy')]:
            with self.assertRaises(ValueError):
                run_case(**update)

    def test_cash_and_steps(self):
        for side, stop in [('short','102'),('long','98')]:
            for slip in range(0, 101, 5):
                x = run_case(side=side, stop=stop, slip_bps=str(slip), available='15', step='3')
                self.assertLessEqual(D(x['modeled_loss']), D(x['budget']))
                self.assertLessEqual(sum(D(x[k]) for k in ['notional','fees','funding']),15)
                self.assertEqual(D(x['contracts']) % 3, 0)
