#!/usr/bin/env python3
"""Offline security boundaries for the one-shot personal metadata comparison."""
import importlib.util
import io
import json
import os
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import Mock, patch

spec = importlib.util.spec_from_file_location(
    'probe', Path(__file__).with_name('probe-package-access.py')
)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)
SHA = 'a' * 40
TOKEN = 'offline-personal-secret'
ENV = {'GITHUB_EVENT_NAME': 'workflow_dispatch', 'GITHUB_REPOSITORY': probe.REPOSITORY,
       'GITHUB_REPOSITORY_OWNER': probe.OWNER, 'GITHUB_ACTOR': probe.OWNER, 'GITHUB_SHA': SHA}
OWNER = {'login': probe.OWNER, 'type': 'User'}
REPO = {'full_name': probe.REPOSITORY, 'owner': OWNER, 'private': True}
BACKEND = {'name': 'hermione-backend', 'owner': OWNER, 'visibility': 'private',
           'package_type': 'container', 'version_count': 2}


class PackageDiagnostics(unittest.TestCase):
    def setUp(self):
        context = patch.dict(os.environ, ENV, clear=True)
        context.start()
        self.addCleanup(context.stop)

    def test_local_scope_and_source_guard_precedes_network(self):
        for key, value in [('GITHUB_REPOSITORY', 'work/hermione'),
                           ('GITHUB_REPOSITORY_OWNER', 'work'), ('GITHUB_ACTOR', 'other'),
                           ('GITHUB_EVENT_NAME', 'push'), ('GITHUB_SHA', 'b' * 40)]:
            with (self.subTest(key=key), patch.dict(os.environ, {key: value}),
                  patch.object(probe, 'request') as network):
                report, status = probe.run(SHA, TOKEN)
                self.assertEqual(status, 1)
                self.assertFalse(report['guard_passed'])
                network.assert_not_called()
        with patch.object(probe, 'request') as network:
            self.assertEqual(probe.run(SHA, None)[1], 1)
            network.assert_not_called()

    def test_repository_guard_stops_probes(self):
        for result in [(403, {'message': 'Forbidden'}), (200, dict(REPO, private=False)),
                       (200, dict(REPO, owner={'login': probe.OWNER, 'type': 'Organization'})),
                       (200, dict(REPO, owner={'login': 1})), (200, [])]:
            with patch.object(probe, 'request', return_value=result) as network:
                report, status = probe.run(SHA, TOKEN)
                self.assertEqual(status, 1)
                self.assertFalse(report['guard_passed'])
                self.assertEqual(network.call_count, 1)
                self.assertEqual(report['probes'], [])

    def test_six_fixed_comparisons_once_and_no_absence_fallback(self):
        failures = [(code, {'message': 'Invalid argument.'}) for code in (400, 403, 404)]
        results = [(200, REPO)] + failures + [(None, None), (404, {}), (400, {})]
        with patch.object(probe, 'request', side_effect=results) as network:
            report, status = probe.run(SHA, TOKEN)
        self.assertEqual(status, 1)
        self.assertTrue(report['guard_passed'])
        self.assertEqual(network.call_count, 7)
        self.assertEqual([r['http_status'] for r in report['probes']],
                         [400, 403, 404, None, 404, 400])
        self.assertNotIn('absent', json.dumps(report))
        self.assertNotIn('passed', report)
        self.assertEqual([c.args[:2] for c in network.call_args_list[1:]],
                         [(path, version) for _, path, version in probe.PROBES])

    def test_list_success_filters_names_and_does_not_claim_complete_inventory(self):
        unrelated = dict(BACKEND, name='unrelated-private-package', owner={'login': 'other'})
        with patch.object(probe, 'request', return_value=(200, [unrelated, BACKEND])):
            rows, valid = probe.probe_results(TOKEN)
        self.assertFalse(valid)  # The direct-object request cannot accept a list.
        self.assertNotIn('unrelated-private-package', json.dumps(rows))
        self.assertNotIn('other', json.dumps(rows))
        self.assertEqual(rows[0]['returned_item_count'], 2)
        self.assertEqual(rows[0]['selected_packages'][0]['package'], 'hermione-backend')
        self.assertNotIn('complete', json.dumps(rows))
        self.assertNotIn('absent', json.dumps(rows))

    def test_successful_private_selected_metadata_and_empty_pages(self):
        replies = [(200, REPO)] + [(200, [])] * 4 + [(200, BACKEND), (200, [])]
        with patch.object(probe, 'request', side_effect=replies):
            report, status = probe.run(SHA, TOKEN)
        self.assertEqual(status, 0)
        selected = report['probes'][4]['selected_packages'][0]
        self.assertEqual(selected, {'package': 'hermione-backend',
                         'personal_owner_verified': True, 'visibility': 'private',
                         'version_count': 2})
        self.assertTrue(report['diagnostic_only'])
        self.assertNotIn('publication_authorized', report)

    def test_selected_privacy_or_owner_failure_is_not_approved(self):
        for updates in [{'visibility': 'public'}, {'visibility': 'internal'},
                        {'owner': {'login': 'work', 'type': 'Organization'}},
                        {'owner': {'login': 42}}, {'package_type': 'npm'}]:
            selected, valid = probe.selected_metadata([dict(BACKEND, **updates)])
            self.assertFalse(valid)
            self.assertEqual(len(selected), 1)
            self.assertNotIn('work', json.dumps(selected))
        self.assertFalse(probe.selected_metadata(['invalid'])[1])

    def test_request_allowlist_prevents_other_endpoints_or_versions(self):
        with patch.object(probe.urllib.request, 'build_opener') as network:
            for path, version in [('orgs/work/packages?package_type=container', probe.OLD_API),
                                  ('https://elsewhere.invalid', probe.OLD_API),
                                  (probe.LIST, 'unreviewed-version')]:
                with self.assertRaises(ValueError):
                    probe.request(path, version, TOKEN)
            network.assert_not_called()

    def test_get_only_versions_timeout_and_no_redirects(self):
        for _, path, version in probe.PROBES:
            response = io.BytesIO(b'[]')
            response.status = 200
            opener = Mock()
            opener.open.return_value = response
            with patch.object(probe.urllib.request, 'build_opener', return_value=opener) as build:
                self.assertEqual(probe.request(path, version, TOKEN), (200, []))
            req = opener.open.call_args.args[0]
            self.assertEqual(req.get_method(), 'GET')
            self.assertEqual(req.full_url, 'https://api.github.com/' + path)
            self.assertEqual(req.get_header('X-github-api-version'), version)
            self.assertEqual(opener.open.call_args.kwargs, {'timeout': 15})
            self.assertIsInstance(build.call_args.args[0], probe.NoRedirect)
        self.assertIsNone(probe.NoRedirect().redirect_request(None, None, 302, '', {},
                                                             'https://elsewhere.invalid'))

    def test_error_body_bounds_and_standard_message_redaction(self):
        message = TOKEN + ' ghs_example github_pat_example Bearer secret Basic secret\n\x1b'
        payload = {'message': message, 'private': 'never-output', 'errors': ['never-output']}
        result = probe.message_only(payload, TOKEN)
        self.assertTrue(all(32 <= ord(c) < 127 for c in result))
        for forbidden in [TOKEN, 'ghs_', 'github_pat_', 'secret', 'never-output']:
            self.assertNotIn(forbidden, result)
        self.assertEqual(len(probe.message_only({'message': 'x' * 900}, TOKEN)), 512)
        self.assertIsNone(probe.message_only({'message': []}, TOKEN))
        for body in (b'x' * 4097, b'invalid-json'):
            stream = io.BytesIO(body)
            with patch.object(stream, 'read', wraps=stream.read) as read:
                self.assertIsNone(probe.read_json(stream, 4096))
                read.assert_called_once_with(4097)
        self.assertEqual(probe.read_json(io.BytesIO(b'{"message":"ok"}'), 4096),
                         {'message': 'ok'})

    def test_http_errors_and_transport_failure_do_not_retry_or_expose_exception(self):
        for status in (400, 403, 404):
            error = urllib.error.HTTPError('https://api.github.com/' + probe.LIST, status,
                                          'unlogged', {}, io.BytesIO(b'{"message":"denied"}'))
            self.addCleanup(error.close)
            opener = Mock()
            opener.open.side_effect = error
            with patch.object(probe.urllib.request, 'build_opener', return_value=opener):
                self.assertEqual(probe.request(probe.LIST, probe.OLD_API, TOKEN),
                                 (status, {'message': 'denied'}))
                self.assertEqual(opener.open.call_count, 1)
        opener.open.side_effect = OSError('never-output private transport detail')
        with patch.object(probe.urllib.request, 'build_opener', return_value=opener):
            self.assertEqual(probe.request(probe.LIST, probe.OLD_API, TOKEN), (None, None))



class SplitDiagnosticCredentials(unittest.TestCase):
    READ = 'offline-personal-read-credential'

    def test_low_level_read_credential_only_for_fixed_package_pairs(self):
        for path, version in [(probe.REPO_PATH, probe.OLD_API),
                              *((p, v) for _, p, v in probe.PROBES)]:
            response = io.BytesIO(b'[]')
            response.status = 200
            opener = Mock()
            opener.open.return_value = response
            with patch.object(probe.urllib.request, 'build_opener', return_value=opener):
                probe.request(path, version, TOKEN, self.READ)
            expected = TOKEN if path == probe.REPO_PATH else self.READ
            self.assertEqual(opener.open.call_args.args[0].get_header('Authorization'),
                             'Bearer ' + expected)
        with patch.object(probe.urllib.request, 'build_opener') as network:
            with self.assertRaises(ValueError):
                probe.request('orgs/work/packages', probe.OLD_API, TOKEN, self.READ)
            network.assert_not_called()

    def test_run_guards_with_job_then_compares_with_read_secret(self):
        with (patch.dict(os.environ, ENV, clear=True),
              patch.object(probe, 'request', side_effect=[(200, REPO)] + [(400, {})] * 6)
              as network):
            report, status = probe.run(SHA, TOKEN, self.READ)
        self.assertEqual(status, 1)
        self.assertEqual(network.call_args_list[0].args, (probe.REPO_PATH, probe.OLD_API, TOKEN))
        self.assertTrue(all(c.args[2:] == (TOKEN, self.READ)
                            for c in network.call_args_list[1:]))
        self.assertEqual(report['package_credential'], 'personal-read-secret')
        for secret in (TOKEN, self.READ):
            self.assertNotIn(secret, json.dumps(report))

    def test_missing_optional_is_job_token_but_read_cannot_replace_missing_job(self):
        for optional in (None, ''):
            opener = Mock()
            response = io.BytesIO(b'[]')
            response.status = 200
            opener.open.return_value = response
            with patch.object(probe.urllib.request, 'build_opener', return_value=opener):
                probe.request(probe.LIST, probe.OLD_API, TOKEN, optional)
            self.assertEqual(opener.open.call_args.args[0].get_header('Authorization'),
                             'Bearer ' + TOKEN)
        with (patch.dict(os.environ, ENV, clear=True), patch.object(probe, 'request') as network):
            self.assertEqual(probe.run(SHA, None, self.READ)[1], 1)
            network.assert_not_called()
        with self.assertRaises(ValueError):
            probe.request(probe.LIST, probe.OLD_API, None, self.READ)

    def test_guard_and_package_messages_redact_both_credentials(self):
        message = {'message': TOKEN + ' ' + self.READ + ' Bearer sample', 'secret': 'unlogged'}
        safe = probe.message_only(message, TOKEN, self.READ)
        for secret in (TOKEN, self.READ, 'sample', 'unlogged'):
            self.assertNotIn(secret, safe)
        with (patch.dict(os.environ, ENV, clear=True),
              patch.object(probe, 'request', return_value=(403, message))):
            report, status = probe.run(SHA, TOKEN, self.READ)
        self.assertEqual(status, 1)
        self.assertIn('[REDACTED]', report['guard_github_message'])
        for secret in (TOKEN, self.READ):
            self.assertNotIn(secret, json.dumps(report))


if __name__ == '__main__':
    unittest.main()
