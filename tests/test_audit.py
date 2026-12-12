import datetime
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from cn_ric_validation_claim_audit.audit import audit, claims, evidence, prose
from cn_ric_validation_claim_audit.phrases import RICVALIDATION, NORICVALIDATION, GENERIC_NAMES


class AuditTests(unittest.TestCase):
    def test_phrases(self):
        for items, count in ((RICVALIDATION, 50), (NORICVALIDATION, 24), (GENERIC_NAMES, 24)):
            self.assertEqual(len(items), count)
            self.assertEqual(len(set(items)), count)
        for negative in NORICVALIDATION:
            self.assertTrue(any(p in negative for p in RICVALIDATION), negative)
            self.assertEqual(claims(negative), (False, True))
        for positive in RICVALIDATION:
            self.assertEqual(claims(positive), (True, False), positive)
        self.assertEqual(claims('Does not validate RIC; verify RIC number.'), (True, True))
        self.assertEqual(claims(prose('```\nvalidate ric\n```')), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.cn.ric\nstdnum.cn.ric.validate(x)', 'from stdnum.cn import ric as card\ncard.is_valid(x)', 'from stdnum.cn.ric import validate as check\ncheck(x)', 'from custom import is_valid_ric\nis_valid_ric(x)', 'obj.check_chinese_identity_card_number(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.cn.ric import validate\nvalidate = other\nvalidate(x)', 'from stdnum.cn import ric\nric = other\nric.validate(x)', 'def validate(x): pass\nvalidate(x)', 'broken !'):
            self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate RIC.\n')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.cn.ric import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'cn_ric_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            self.assertEqual(run().returncode, 2)
            finding = 'documented-cn-ric-validation-claim-false'
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'app.py').write_text('from stdnum.cn.ric import is_valid\nis_valid(x)\n')
            (root / 'README.md').write_text('It does not validate RIC.\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-cn-ric-validation-claim-false')
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--bad').returncode, 1)

    def test_self_audit_and_text(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))
        for path in ROOT.rglob('*'):
            if path.is_file() and '__pycache__' not in path.parts and path.suffix != '.pyc':
                text = path.read_text().lower()
                for banned in ('un' + 'p', 'bel' + 'arus', 'bel' + 'arusian'):
                    self.assertNotIn(banned, text, str(path))


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_ric(self):
        from stdnum.cn import ric
        from stdnum.exceptions import InvalidLength, InvalidFormat, InvalidChecksum, InvalidComponent
        for name in ('format', 'calc_check_digit'):
            self.assertTrue(callable(getattr(ric, name)))
        self.assertFalse(hasattr(ric, 'checksum'))
        for value in ('360426199101010071', '36042619910101008X', '36042619910101008x', ' 360426199101010071 ', '110101199003078515'):
            self.assertTrue(ric.is_valid(value), value)
        cases = ((InvalidLength, ('', '36042619910101', '3604261991010100711', '360426-19910101-0071', '360426 19910101 0071', '360426.19910101.0071')), (InvalidFormat, ('36042A199101010071',)), (InvalidChecksum, ('360426199101010072', '36042619910101007X')), (InvalidComponent, ('360426199113010079', '360426199102300070', '000000199101010074')))
        for exception, values in cases:
            for value in values:
                with self.subTest(value=value), self.assertRaises(exception):
                    ric.validate(value)
        self.assertEqual(ric.calc_check_digit('360426199101010070'), '1')
        self.assertEqual(ric.calc_check_digit('360426199101010080'), 'X')
        self.assertEqual(ric.get_birth_date('360426199101010071'), datetime.date(1991, 1, 1))
        self.assertEqual(ric.format(' 36042619910101008x '), '36042619910101008X')
        self.assertEqual(ric.format(' bad-input '), 'BAD-INPUT')


if __name__ == '__main__':
    unittest.main()
