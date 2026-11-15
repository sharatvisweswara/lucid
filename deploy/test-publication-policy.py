#!/usr/bin/env python3
"""Offline regression checks for the publication security boundary."""
import copy
import importlib.util
import os
from pathlib import Path
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('publication', Path(__file__).with_name('verify-publication.py'))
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
            with self.subTest(key=key), patch.dict(os.environ, {key: value}):
                with self.assertRaises(policy.PolicyError):
                    self.verify()
        self.assertEqual(self.calls, [])

    def test_org_or_public_repository_rejected(self):
        for repo in [dict(REPO, private=False), dict(REPO, owner=dict(OWNER, type='Organization'))]:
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
        self.versions = [{'name': DIGEST, 'metadata': {'container': {'tags': ['v0.1.0-rc.1-arm64']}}}]
        self.assertEqual(self.verify('post', DIGEST)['packages'][0]['digest'], DIGEST)
        with self.assertRaises(policy.PolicyError):
            self.verify('post', 'sha256:' + 'c' * 64)
        self.packages = []
        with self.assertRaises(policy.PolicyError):
            self.verify('post', DIGEST)

    def test_access_failure_is_never_new_package(self):
        with patch.object(policy, 'api', side_effect=[REPO, policy.PolicyError('HTTP 403')]):
            with self.assertRaises(policy.PolicyError):
                policy.verify('v0.1.0-rc.1', REVISION, 'pre', policy.PACKAGES, None)

    def test_pagination_not_truncated(self):
        rows = [{'name': str(i)} for i in range(100)]
        with patch.object(policy, 'api', side_effect=[rows, [{'name': 'last'}]]):
            self.assertEqual(len(policy.pages('users/x/packages?package_type=container')), 101)


if __name__ == '__main__':
    unittest.main()
