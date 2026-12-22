"""Profile tests: no data, DuckDB, Polars, or Streamlit required."""
import unittest
from unittest.mock import patch
from src.runtime_config import GROUPS, PROFILE_ENV, resolve_profile, apply_cache_capacity

class TestRuntimeConfig(unittest.TestCase):
    def test_default_local(self):
        with patch.dict('os.environ', {}, clear=True):
            profile = resolve_profile()
        self.assertEqual(profile.name, 'local')
        self.assertEqual(profile.memory_limit, '4GB')
        self.assertEqual(sum(profile.max_entries), 120)
        self.assertEqual(profile.max_payload_bytes, 16*1024**2)
        self.assertFalse(profile.serialize_queries)

    def test_constrained(self):
        with patch.dict('os.environ', {PROFILE_ENV: 'constrained'}):
            profile = resolve_profile()
        self.assertEqual(profile.memory_limit, '512MB')
        self.assertEqual(profile.threads, 1)
        self.assertEqual(sum(profile.max_entries), 14)
        self.assertEqual(profile.max_payload_bytes, 4*1024**2)
        self.assertTrue(profile.serialize_queries)

    def test_unknown_profile_rejected(self):
        for invalid in ('', 'cloud', 'unknown'):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                resolve_profile(invalid)

    def test_local_thread_bound(self):
        for cpu, expected in ((None,1),(1,1),(20,4)):
            with patch('src.runtime_config.os.cpu_count', return_value=cpu):
                self.assertEqual(resolve_profile('local').threads, expected)

    def test_policy_copy_and_disabled_groups(self):
        original = {group: {'enabled':True,'ttl':900,'max_entries':32} for group in GROUPS}
        original['csv_export'] = {'enabled':False,'ttl':None,'max_entries':None}
        original['full_fact_dataset'] = dict(original['csv_export'])
        updated = apply_cache_capacity(original, resolve_profile('constrained'))
        self.assertEqual(sum(updated[g]['max_entries'] for g in GROUPS), 14)
        self.assertEqual(original[GROUPS[0]]['max_entries'], 32)
        self.assertEqual(updated['csv_export'], original['csv_export'])
        self.assertEqual(updated['full_fact_dataset'], original['full_fact_dataset'])
        self.assertEqual(updated[GROUPS[0]]['ttl'], 900)

    def test_diagnostics(self):
        profile = resolve_profile('constrained')
        info = profile.diagnostics()
        self.assertEqual(sum(info['cache_entries'].values()),14)
        self.assertEqual(info['name'], 'constrained')
        info['cache_entries'][GROUPS[0]] = 99
        self.assertEqual(profile.diagnostics()['cache_entries'][GROUPS[0]],2)

if __name__ == '__main__':
    unittest.main()
