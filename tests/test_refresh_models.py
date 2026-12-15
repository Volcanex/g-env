"""bin/refresh-models: AA fixture through the code-only update, and the missing-key exit."""
import contextlib
import copy
import datetime as dt
import io
import json
import os
from importlib.machinery import SourceFileLoader
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
_loader = SourceFileLoader('refresh_models', str(REPO / 'bin/refresh-models'))
_spec = importlib.util.spec_from_loader('refresh_models', _loader)
rm = importlib.util.module_from_spec(_spec)
_loader.exec_module(rm)

TODAY = dt.date(2026, 12, 15)


def rec(slug, creator, score, cost, ttft, released='2026-09-01'):
    """One record in the documented free-tier shape of GET /api/v2/language/models/free."""
    return {
        'id': f'id-{slug}', 'name': slug, 'slug': slug, 'release_date': released,
        'model_creator': {'id': f'c-{creator}', 'name': creator, 'color': '#000'},
        'evaluations': {'artificial_analysis_intelligence_index': score, 'artificial_analysis_coding_index': None},
        'artificial_analysis_intelligence_index_cost': {'total_cost': cost * 700 if cost else None,
                                                        'cost_per_task': {'total_cost': cost}},
        'pricing': {'price_1m_input_tokens': 5, 'price_1m_output_tokens': 25},
        'performance': {'median_time_to_first_token_seconds': None, 'median_time_to_first_answer_token_seconds': None},
        'performance_v3': {'mean_output_tokens_per_second': 50, 'mean_time_to_first_token_seconds': 1.0,
                           'mean_time_to_first_answer_token_seconds': ttft},
    }


def current():
    src = 'https://artificialanalysis.ai/models/comparisons/claude-opus-5-5-vs-claude-sonnet-5-5'
    cell = lambda m, e, s, c, t: {'model': m, 'effort': e, 'score': s, 'cost_usd': c, 'ttft_s': t,
                                  'benchmark': 'Artificial Analysis Intelligence Index v5.0.2', 'source': src}
    return {
        'as_of': '2026-12-14',
        'sources': [{'id': 'AA', 'name': 'Artificial Analysis Intelligence Index v5.0.2', 'url': 'https://artificialanalysis.ai/'}],
        'models': [
            {'id': 'opus-5.5', 'vendor': 'anthropic', 'access': 'claude-sub', 'released': '2026-09-22',
             'scores': {'AA': 59, 'TB4': 59.6, 'DA': 1480}, 'cost': '1x', 'role': 'orchestrator',
             'sources': {'AA': src, 'TB4': 'https://artificialanalysis.ai/models/claude-opus-5-5', 'DA': 'https://www.designarena.ai/models'}},
            {'id': 'sonnet-5.5', 'vendor': 'anthropic', 'access': 'claude-sub', 'released': '2026-09-28',
             'scores': {'AA': 55}, 'cost': '0.5x', 'role': 'precision worker', 'sources': {'AA': src}},
            {'id': 'gpt-6.1-sol', 'vendor': 'openai', 'access': 'codex-sub', 'released': '2026-09-29',
             'scores': {'AA': 46}, 'cost': '~Sonnet price', 'role': 'default worker', 'note': 'at medium; high 50',
             'sources': {'AA': 'https://artificialanalysis.ai/models/gpt-6-1-sol'}},
        ],
        'effort_ladder': [cell('sonnet-5.5', 'low', 26, 0.51, 3), cell('opus-5.5', 'low', 35, 0.98, 6),
                          cell('sonnet-5.5', 'high', 41, 1.64, 11), cell('opus-5.5', 'xhigh', 58, 6.05, 107)],
        'codex_ladder': [dict(cell('gpt-6.1-sol', 'low', 35, 0.16, 3), source='https://artificialanalysis.ai/models/gpt-6-1-sol', note='keep me'),
                         dict(cell('gpt-6.1-sol', 'high', 50, 0.59, 55), source='https://artificialanalysis.ai/models/gpt-6-1-sol')],
        'quota_note': 'quota proxy',
    }


FIXTURE = [
    rec('claude-opus-5-5', 'Anthropic', 60, 12.0, 300),
    rec('claude-opus-5-5-low', 'Anthropic', 36, 0.97, 5.6),
    rec('claude-opus-5-5-xhigh', 'Anthropic', 58, 6.0, 100.4),
    rec('claude-sonnet-5-5', 'Anthropic', 56, 4.0, 60),
    rec('claude-sonnet-5-5-low', 'Anthropic', 26, 0.5, 3.2),
    # sonnet high now dominated by opus low? no: make it dominated (lower score, higher cost and ttft)
    rec('claude-sonnet-5-5-high', 'Anthropic', 34, 1.7, 12),
    rec('gpt-6-1-sol-medium', 'OpenAI', 47, 0.36, 8),
    rec('gpt-6-1-sol-low', 'OpenAI', 20, 0.9, 30),  # dominated, but codex_ladder is never pruned
    rec('gpt-6-1-sol-high', 'OpenAI', 51, None, None),
    rec('gpt-7-sol', 'OpenAI', 70, 3.0, 50, released='2026-12-10'),
    rec('gpt-7-sol-low', 'OpenAI', 50, 0.3, 5, released='2026-12-10'),
    rec('glm-5-3', 'Z AI', 32, 5.01, 79, released='2026-12-01'),
]


class ApplyAA(unittest.TestCase):
    def setUp(self):
        self.before = current()
        self.out, self.report = rm.apply_aa(copy.deepcopy(self.before), FIXTURE, '5.0', TODAY)

    def models(self):
        return {m['id']: m for m in self.out['models']}

    def test_numbers_updated(self):
        m = self.models()
        self.assertEqual(m['opus-5.5']['scores']['AA'], 60)  # bare slug = max
        self.assertEqual(m['sonnet-5.5']['scores']['AA'], 56)
        self.assertEqual(m['gpt-6.1-sol']['scores']['AA'], 47)  # note says "at medium"
        cells = {(c['model'], c['effort']): c for c in self.out['effort_ladder']}
        self.assertEqual((cells[('opus-5.5', 'low')]['score'], cells[('opus-5.5', 'low')]['cost_usd'],
                          cells[('opus-5.5', 'low')]['ttft_s']), (36, 0.97, 6))
        self.assertEqual(cells[('opus-5.5', 'xhigh')]['ttft_s'], 100)
        self.assertEqual(self.out['as_of'], TODAY.isoformat())

    def test_untouched_fields_preserved(self):
        m = self.models()
        self.assertEqual(m['opus-5.5']['scores']['TB4'], 59.6)
        self.assertEqual(m['opus-5.5']['scores']['DA'], 1480)
        for key in ('released', 'role', 'cost', 'sources', 'access'):
            self.assertEqual(m['opus-5.5'][key], self.before['models'][0][key])
        self.assertEqual(m['gpt-6.1-sol']['note'], 'at medium; high 50')
        self.assertEqual(self.out['quota_note'], 'quota proxy')
        codex = {c['effort']: c for c in self.out['codex_ladder']}
        self.assertEqual(codex['low']['note'], 'keep me')
        # nulls from AA leave the stored number alone
        self.assertEqual((codex['high']['score'], codex['high']['cost_usd'], codex['high']['ttft_s']), (51, 0.59, 55))
        # same major.minor keeps the patch-level benchmark name
        self.assertTrue(all(c['benchmark'].endswith('v5.0.2') for c in self.out['effort_ladder']))
        self.assertTrue(all(rm.is_url(c['source']) for c in self.out['effort_ladder'] + self.out['codex_ladder']))
        self.assertEqual(len(self.out['models']), len(self.before['models']))

    def test_dominance_applied(self):
        keys = [(c['model'], c['effort']) for c in self.out['effort_ladder']]
        self.assertNotIn(('sonnet-5.5', 'high'), keys)
        self.assertEqual(keys, [('sonnet-5.5', 'low'), ('opus-5.5', 'low'), ('opus-5.5', 'xhigh')])
        costs = [c['cost_usd'] for c in self.out['effort_ladder']]
        self.assertEqual(costs, sorted(costs))
        self.assertEqual(len(self.out['codex_ladder']), 2)  # never pruned

    def test_new_upstream_reported_not_added(self):
        self.assertEqual(self.report['new_upstream'], ['gpt-7-sol (openai, 2026-12-10)'])
        self.assertNotIn('gpt-7-sol', self.models())

    def test_version_bump_renames(self):
        out, _ = rm.apply_aa(current(), FIXTURE, '5.1', TODAY)
        self.assertEqual(out['effort_ladder'][0]['benchmark'], 'Artificial Analysis Intelligence Index v5.1')


class MissingKey(unittest.TestCase):
    def test_exit_2_with_env_line(self):
        env = {k: v for k, v in os.environ.items() if k != rm.KEY_NAME}
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(rm, 'instance', return_value=None), \
                mock.patch.object(rm.Path, 'home', return_value=Path(home)), \
                mock.patch.object(rm, 'fetch_aa', side_effect=AssertionError('must not fetch')):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = rm.main(['--dry-run'])
        self.assertEqual(code, 2)
        self.assertTrue(out.getvalue().startswith('env: ARTIFICIAL_ANALYSIS_API_KEY missing'))


if __name__ == '__main__':
    unittest.main()
