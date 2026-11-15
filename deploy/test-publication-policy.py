#!/usr/bin/env python3
"""Offline regression checks for the publication security boundary."""
import copy
import importlib.util
import io
import json
import os
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import Mock, patch

spec = importlib.util.spec_from_file_location(
    'publication', Path(__file__).with_name('verify-publication.py')
)
policy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(policy)
REVISION = 'a' * 40
DIGEST = 'sha256:' + 'b' * 64
ENV = {'GITHUB_REPOSITORY': policy.REPOSITORY, 'GITHUB_REPOSITORY_OWNER': policy.OWNER,
       'GITHUB_ACTOR': policy.OWNER, 'GITHUB_EVENT_NAME': 'workflow_dispatch',
       'HERMIONE_PUBLICATION_ENABLED': 'true', 'GITHUB_SHA': REVISION}
OWNER = {'login': policy.OWNER, 'type': 'User'}
REPO = {'full_name': policy.REPOSITORY, 'private': True, 'owner': OWNER}
PACKAGE = {'name': 'hermione-backend', 'visibility': 'private', 'owner': OWNER,
           'package_type': 'container'}


class PublicationPolicy(unittest.TestCase):
    def setUp(self):
        self.environment = patch.dict(os.environ, ENV, clear=True)
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.repo = copy.deepcopy(REPO)
        self.packages = [copy.deepcopy(PACKAGE)]
        self.versions = []
        self.calls = []

    def api(self, path):
        self.calls.append(path)
        if path.startswith('repos/'):
            return self.repo
        if path.startswith('users/' + policy.OWNER + '/packages?'):
            return self.packages
        if '/versions?' in path:
            return self.versions
        return self.packages[0]

    def verify(self, phase='pre', digest=None):
        with patch.object(policy, 'api', self.api):
            return policy.verify('v0.1.0-rc.1', REVISION, phase, ('hermione-backend',), digest)

    def test_private_new_and_existing(self):
        self.assertEqual(self.verify()['packages'][0]['visibility'], 'private')
        self.packages = []
        self.assertEqual(self.verify()['packages'][0]['state'], 'absent-in-authorized-list')

    def test_wrong_scope_rejected_before_network(self):
        for key, value in [('GITHUB_REPOSITORY', 'work/hermione'),
                           ('GITHUB_REPOSITORY_OWNER', 'work'), ('GITHUB_ACTOR', 'other'),
                           ('GITHUB_EVENT_NAME', 'push'), ('HERMIONE_PUBLICATION_ENABLED', ''),
                           ('GITHUB_SHA', 'c' * 40)]:
            with (
                self.subTest(key=key),
                patch.dict(os.environ, {key: value}),
                self.assertRaises(policy.PolicyError),
            ):
                self.verify()
        self.assertEqual(self.calls, [])

    def test_org_or_public_repository_rejected(self):
        for repo in [
            dict(REPO, private=False),
            dict(REPO, owner=dict(OWNER, type='Organization')),
        ]:
            self.repo = repo
            with self.assertRaises(policy.PolicyError):
                self.verify()

    def test_public_internal_wrong_owner_package_rejected(self):
        for updates in [{'visibility': 'public'}, {'visibility': 'internal'},
                        {'owner': dict(OWNER, login='work')},
                        {'owner': dict(OWNER, type='Organization')}]:
            self.packages = [dict(PACKAGE, **updates)]
            with self.assertRaises(policy.PolicyError):
                self.verify()

    def test_candidate_collision_any_architecture_rejected(self):
        for tag in ['v0.1.0-rc.1', 'v0.1.0-rc.1-arm64', 'v0.1.0-rc.1-amd64']:
            self.versions = [{'metadata': {'container': {'tags': [tag]}}}]
            with self.subTest(tag=tag), self.assertRaises(policy.PolicyError):
                self.verify()

    def test_post_requires_private_tag_and_digest(self):
        self.versions = [{
            'name': DIGEST, 'metadata': {'container': {'tags': ['v0.1.0-rc.1-arm64']}}
        }]
        self.assertEqual(self.verify('post', DIGEST)['packages'][0]['digest'], DIGEST)
        with self.assertRaises(policy.PolicyError):
            self.verify('post', 'sha256:' + 'c' * 64)
        self.packages = []
        with self.assertRaises(policy.PolicyError):
            self.verify('post', DIGEST)

    def test_access_failure_is_never_new_package(self):
        with (
            patch.object(policy, 'api', side_effect=[REPO, policy.PolicyError('HTTP 403')]),
            self.assertRaises(policy.PolicyError),
        ):
            policy.verify('v0.1.0-rc.1', REVISION, 'pre', policy.PACKAGES, None)

    def test_pagination_not_truncated(self):
        rows = [{'name': str(i)} for i in range(100)]
        with patch.object(policy, 'api', side_effect=[rows, [{'name': 'last'}]]):
            self.assertEqual(len(policy.pages('users/x/packages?package_type=container')), 101)


DIAGNOSTIC_PATH = 'users/sharatvisweswara/packages?package_type=container&per_page=100&page=1'
DIAGNOSTIC_TOKEN = 'offline-private-token'


class PublicationDiagnostics(unittest.TestCase):
    def error(self, body, status=400):
        exc = urllib.error.HTTPError(
            "https://api.github.com/" + DIAGNOSTIC_PATH,
            status,
            "HTTP failure",
            {},
            io.BytesIO(body),
        )
        self.addCleanup(exc.close)
        return exc

    def test_standard_message_and_no_arbitrary_fields(self):
        e = self.error(
            json.dumps(
                {
                    "message": "Invalid argument",
                    "private": "never-output",
                    "errors": [{"secret": "never-output"}],
                }
            ).encode()
        )
        self.assertEqual(
            policy.safe_github_error_message(e, DIAGNOSTIC_PATH, DIAGNOSTIC_TOKEN),
            "Invalid argument",
        )

    def test_masking_before_truncation(self):
        e = self.error(
            json.dumps(
                {
                    "message": "x" * 500
                    + " "
                    + DIAGNOSTIC_TOKEN
                    + " ghs_example123 github_pat_example123 Bearer sample Basic sample"
                }
            ).encode()
        )
        result = policy.safe_github_error_message(e, DIAGNOSTIC_PATH, DIAGNOSTIC_TOKEN)
        self.assertLessEqual(len(result), 512)
        self.assertNotIn(DIAGNOSTIC_TOKEN, result)
        self.assertNotIn("ghs_", result)
        self.assertNotIn("github_pat_", result)
        self.assertNotIn("sample", result)
        for value in [
            DIAGNOSTIC_TOKEN,
            "ghs_example123",
            "github_pat_example123",
            "Bearer sample",
            "Basic sample",
        ]:
            result = policy.safe_github_error_message(
                self.error(json.dumps({"message": value}).encode()),
                DIAGNOSTIC_PATH,
                DIAGNOSTIC_TOKEN,
            )
            self.assertEqual(result, "[REDACTED]")

    def test_control_characters_removed(self):
        result = policy.safe_github_error_message(
            self.error(json.dumps({"message": "Invalid\nargument\r\x1b[31m"}).encode()),
            DIAGNOSTIC_PATH,
            DIAGNOSTIC_TOKEN,
        )
        self.assertTrue(all(32 <= ord(c) < 127 for c in result))
        self.assertNotIn("\n", result)

    def test_bad_bodies_are_omitted(self):
        prefix, suffix = b'{"message":"', b'"}'
        at_limit = prefix + b'x' * (4096 - len(prefix) - len(suffix)) + suffix
        self.assertEqual(len(at_limit), 4096)
        self.assertEqual(
            policy.safe_github_error_message(
                self.error(at_limit), DIAGNOSTIC_PATH, DIAGNOSTIC_TOKEN
            ),
            'x' * 512,
        )
        for payload in [b"not-json", b"[]", b"null", b'{"message":123}', b"x" * 4097]:
            self.assertIsNone(
                policy.safe_github_error_message(
                    self.error(payload), DIAGNOSTIC_PATH, DIAGNOSTIC_TOKEN
                )
            )
        exc = self.error(b"")
        with patch.object(exc, "read", side_effect=RuntimeError("read failed")):
            self.assertIsNone(
                policy.safe_github_error_message(exc, DIAGNOSTIC_PATH, DIAGNOSTIC_TOKEN)
            )

    def test_other_endpoint_not_read(self):
        e = self.error(b'{"message":"not allowed"}')
        with patch.object(e, "read", side_effect=AssertionError("body must not be read")):
            self.assertIsNone(
                policy.safe_github_error_message(
                    e, "repos/sharatvisweswara/hermione", DIAGNOSTIC_TOKEN
                )
            )

    def test_api_remains_fail_closed_no_retry(self):
        for status in (400, 403, 404):
            with (
                self.subTest(status=status),
                patch.dict(os.environ, {"GH_TOKEN": DIAGNOSTIC_TOKEN}, clear=True),
                patch.object(
                    policy.urllib.request.OpenerDirector,
                    "open",
                    side_effect=self.error(b'{"message":"Invalid argument"}', status=status),
                ) as network,
                self.assertRaises(policy.PolicyError) as caught,
            ):
                policy.api(DIAGNOSTIC_PATH)
            self.assertEqual(network.call_count, 1)
            self.assertIn(f"HTTP {status}", str(caught.exception))
            self.assertIn("GitHub message: Invalid argument", str(caught.exception))



class SplitPublicationCredentials(unittest.TestCase):
    JOB = 'offline-job-credential'
    READ = 'offline-personal-read-credential'

    def setUp(self):
        context = patch.dict(os.environ, {'GH_TOKEN': self.JOB,
                            'HERMIONE_PACKAGE_READ_TOKEN': self.READ}, clear=True)
        context.start()
        self.addCleanup(context.stop)

    def observed_request(self, path):
        with patch.object(policy.urllib.request.OpenerDirector, 'open',
                          return_value=io.BytesIO(b'{}')) as network:
            policy.api(path)
        self.assertEqual(network.call_count, 1)
        request = network.call_args.args[0]
        self.assertEqual(request.get_method(), 'GET')
        self.assertTrue(request.full_url.startswith('https://api.github.com/'))
        return request

    def test_personal_metadata_and_versions_use_only_read_credential(self):
        paths = [DIAGNOSTIC_PATH, DIAGNOSTIC_PATH.rsplit('=', 1)[0] + '=100']
        for package in policy.PACKAGES:
            base = f'users/{policy.OWNER}/packages/container/{package}'
            paths += [base, base + '/versions?per_page=100&page=1',
                      base + '/versions?per_page=100&page=100']
        for path in paths:
            with self.subTest(path=path):
                self.assertTrue(policy.is_package_metadata_path(path))
                self.assertEqual(self.observed_request(path).get_header('Authorization'),
                                 'Bearer ' + self.READ)

    def test_read_credential_excluded_from_repo_other_owner_host_and_write_paths(self):
        for path in [f'repos/{policy.REPOSITORY}', 'users/other/packages?package_type=container',
                     'https://elsewhere.invalid/packages', 'orgs/work/packages',
                     'user/packages?package_type=container',
                     'users/sharatvisweswara/packages/container/unrelated',
                     'users/sharatvisweswara/packages/container/hermione-backend/versions/1',
                     DIAGNOSTIC_PATH + '&unexpected=1',
                     DIAGNOSTIC_PATH.rsplit('=', 1)[0] + '=101']:
            with self.subTest(path=path):
                self.assertFalse(policy.is_package_metadata_path(path))
                self.assertEqual(self.observed_request(path).get_header('Authorization'),
                                 'Bearer ' + self.JOB)

    def test_missing_optional_credential_keeps_job_token_and_fails_closed(self):
        for optional in (None, ''):
            env = {'GH_TOKEN': self.JOB}
            if optional is not None:
                env['HERMIONE_PACKAGE_READ_TOKEN'] = optional
            error = urllib.error.HTTPError('https://api.github.com/' + DIAGNOSTIC_PATH,
                                          403, 'Denied', {}, io.BytesIO(b'{}'))
            self.addCleanup(error.close)
            with (patch.dict(os.environ, env, clear=True),
                  patch.object(policy.urllib.request.OpenerDirector, 'open',
                               side_effect=error) as network,
                  self.assertRaises(policy.PolicyError)):
                policy.api(DIAGNOSTIC_PATH)
            self.assertEqual(network.call_count, 1)
            self.assertEqual(network.call_args.args[0].get_header('Authorization'),
                             'Bearer ' + self.JOB)

    def test_read_credential_does_not_replace_missing_job_identity(self):
        with (patch.dict(os.environ, {'HERMIONE_PACKAGE_READ_TOKEN': self.READ}, clear=True),
              patch.object(policy.urllib.request.OpenerDirector, 'open') as network,
              self.assertRaises(policy.PolicyError)):
            policy.api(DIAGNOSTIC_PATH)
        network.assert_not_called()

    def test_read_error_redacts_both_credentials_and_does_not_retry_job_token(self):
        body = json.dumps({'message': self.JOB + ' ' + self.READ + ' Bearer sample'}).encode()
        error = urllib.error.HTTPError('https://api.github.com/' + DIAGNOSTIC_PATH,
                                      400, 'Denied', {}, io.BytesIO(body))
        self.addCleanup(error.close)
        with (patch.object(policy.urllib.request.OpenerDirector, 'open',
                           side_effect=error) as network,
              self.assertRaises(policy.PolicyError) as caught):
            policy.api(DIAGNOSTIC_PATH)
        self.assertEqual(network.call_count, 1)
        self.assertEqual(network.call_args.args[0].get_header('Authorization'),
                         'Bearer ' + self.READ)
        for secret in (self.JOB, self.READ, 'sample'):
            self.assertNotIn(secret, str(caught.exception))
        self.assertIn('HTTP 400', str(caught.exception))
        self.assertIn('[REDACTED]', str(caught.exception))

    def test_redirect_cannot_forward_read_credential(self):
        error = urllib.error.HTTPError('https://api.github.com/' + DIAGNOSTIC_PATH,
                                      302, 'Redirect', {}, io.BytesIO(b'{}'))
        self.addCleanup(error.close)
        opener = Mock()
        opener.open.side_effect = error
        with (patch.object(policy.urllib.request, 'build_opener', return_value=opener) as build,
              self.assertRaises(policy.PolicyError)):
            policy.api(DIAGNOSTIC_PATH)
        handler = build.call_args.args[0]
        self.assertIsInstance(handler, policy.NoRedirect)
        self.assertIsNone(handler.redirect_request(None, None, 302, '', {},
                                                  'https://elsewhere.invalid'))
        self.assertEqual(opener.open.call_count, 1)


if __name__ == '__main__':
    unittest.main()
