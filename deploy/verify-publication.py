#!/usr/bin/env python3
"""Read-only, fail-closed policy checks for the personal private GHCR release."""
import argparse
import json
import os
from pathlib import Path
import re
import urllib.error
import urllib.request

OWNER = 'sharatvisweswara'
REPOSITORY = f'{OWNER}/hermione'
PACKAGES = ('hermione-backend', 'hermione-web')


class PolicyError(Exception):
    pass


def api(path):
    token = os.environ.get('GH_TOKEN')
    if not token:
        raise PolicyError('GH_TOKEN is required; no anonymous fallback')
    request = urllib.request.Request('https://api.github.com/' + path, headers={
        'Authorization': 'Bearer ' + token,
        'Accept': 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28',
    })
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        # Do not expose response bodies, request headers or credentials.
        raise PolicyError(f'GitHub metadata request failed: HTTP {exc.code} ({path})') from None
    except (urllib.error.URLError, ValueError):
        raise PolicyError('GitHub metadata unavailable or invalid; refusing publication') from None


def pages(path):
    result = []
    for page in range(1, 101):
        rows = api(f'{path}{"&" if "?" in path else "?"}per_page=100&page={page}')
        if not isinstance(rows, list):
            raise PolicyError('Expected paginated metadata list')
        result.extend(rows)
        if len(rows) < 100:
            return result
    raise PolicyError('Metadata pagination limit reached; refusing partial evidence')


def validate_request(version, revision):
    if os.environ.get('GITHUB_REPOSITORY', '').lower() != REPOSITORY:
        raise PolicyError('Only sharatvisweswara/hermione may publish')
    if os.environ.get('GITHUB_REPOSITORY_OWNER', '').lower() != OWNER:
        raise PolicyError('Only the personal owner may publish')
    if os.environ.get('GITHUB_ACTOR', '').lower() != OWNER:
        raise PolicyError('Publication must be operated by the personal owner')
    if os.environ.get('GITHUB_EVENT_NAME') != 'workflow_dispatch':
        raise PolicyError('Publication requires explicit manual dispatch')
    if os.environ.get('HERMIONE_PUBLICATION_ENABLED') != 'true':
        raise PolicyError('Repository publication opt-in is absent')
    if not re.fullmatch(r'v\d+\.\d+\.\d+(?:-[a-zA-Z0-9.-]+)?', version):
        raise PolicyError('Invalid release version')
    if not re.fullmatch(r'[a-f0-9]{40}', revision) or revision != os.environ.get('GITHUB_SHA'):
        raise PolicyError('Reviewed source revision must equal the workflow SHA')
    repo = api(f'repos/{REPOSITORY}')
    owner = repo.get('owner', {})
    if (repo.get('full_name', '').lower() != REPOSITORY or repo.get('private') is not True
            or owner.get('login', '').lower() != OWNER or owner.get('type') != 'User'):
        raise PolicyError('Repository must be private and owned by the selected personal user')


def verify(version, revision, phase, selected, digest):
    validate_request(version, revision)
    available = {p['name']: p for p in pages(f'users/{OWNER}/packages?package_type=container')}
    evidence = []
    for package in selected:
        base = f'users/{OWNER}/packages/container/{package}'
        if package not in available:
            if phase == 'post':
                raise PolicyError(f'Published package not visible: {package}')
            # A 200 fully paginated listing is required; 401/403/404 never means absent.
            evidence.append({'package': package, 'state': 'absent-in-authorized-list',
                             'new_package_policy': 'GHCR defaults new packages to private'})
            continue
        metadata = api(base)
        owner = metadata.get('owner', {})
        if (metadata.get('visibility') != 'private' or metadata.get('name') != package
                or metadata.get('package_type') != 'container'
                or owner.get('login', '').lower() != OWNER or owner.get('type') != 'User'):
            raise PolicyError(f'Package must be private and personally owned: {package}')
        versions = pages(base + '/versions')
        if phase == 'pre':
            for entry in versions:
                tags = entry.get('metadata', {}).get('container', {}).get('tags', [])
                if any(t == version or t.startswith(version + '-') for t in tags):
                    raise PolicyError(f'Candidate version already exists: {package}/{version}')
        else:
            matches = [v for v in versions if v.get('name') == digest
                       and version + '-arm64' in v.get('metadata', {}).get('container', {}).get('tags', [])]
            if len(matches) != 1:
                raise PolicyError(f'Published arm64 tag/digest cannot be verified: {package}')
        evidence.append({'package': package, 'visibility': 'private', 'owner': OWNER,
                         'digest': digest if phase == 'post' else None})
    return {'repository': REPOSITORY, 'source_revision': revision, 'version': version,
            'platform': 'linux/arm64', 'phase': phase, 'packages': evidence}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--phase', choices=('pre', 'post'), required=True)
    parser.add_argument('--version', required=True)
    parser.add_argument('--revision', required=True)
    parser.add_argument('--package', choices=PACKAGES)
    parser.add_argument('--digest')
    parser.add_argument('--evidence', type=Path, required=True)
    args = parser.parse_args()
    if args.phase == 'post' and (not args.package or not args.digest
                                or not re.fullmatch(r'sha256:[a-f0-9]{64}', args.digest)):
        parser.error('post requires one package and its sha256 manifest digest')
    try:
        evidence = verify(args.version, args.revision, args.phase,
                          (args.package,) if args.package else PACKAGES, args.digest)
    except (PolicyError, KeyError, TypeError) as exc:
        args.evidence.parent.mkdir(parents=True, exist_ok=True)
        args.evidence.write_text(json.dumps({'passed': False, 'error': str(exc)}, indent=2) + '\n')
        raise SystemExit(str(exc)) from None
    evidence['passed'] = True
    args.evidence.parent.mkdir(parents=True, exist_ok=True)
    args.evidence.write_text(json.dumps(evidence, indent=2) + '\n')
    print(f'PASS: personal/private publication {args.phase} checks')


if __name__ == '__main__':
    main()
