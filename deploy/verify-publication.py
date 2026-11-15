#!/usr/bin/env python3
"""Read-only, fail-closed policy checks for the personal private GHCR release."""
import argparse
import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path

OWNER = 'sharatvisweswara'
REPOSITORY = f'{OWNER}/hermione'
PACKAGES = ('hermione-backend', 'hermione-web')


class PolicyError(Exception):
    pass


def safe_github_error_message(exc, path, token, *other_tokens):
    # Only diagnose the exact failed owner-scoped listing, never arbitrary URLs.
    if path != "users/sharatvisweswara/packages?package_type=container&per_page=100&page=1":
        return None
    try:
        payload = exc.read(4097)
        if len(payload) > 4096:
            return None
        message = json.loads(payload).get("message")
        if not isinstance(message, str):
            return None
    except Exception:
        # Best-effort diagnostics must never replace the original policy failure.
        return None
    secrets = {value for value in (token, *other_tokens) if value}
    for secret in sorted(secrets, key=len, reverse=True):
        message = message.replace(secret, "[REDACTED]")
    message = re.sub(r"(?:github_pat_|gh[pousr]_)[A-Za-z0-9_]+", "[REDACTED]", message)
    message = re.sub(r"(?i)\b(?:bearer|basic)\s+\S+", "[REDACTED]", message)
    # One printable ASCII line prevents log control/annotation injection.
    message = " ".join("".join(c if 32 <= ord(c) < 127 else " " for c in message).split())
    return message[:512] or None


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def is_package_metadata_path(path):
    # Only the exact personal read endpoints and bounded pagination already used.
    page = r'(?:[1-9][0-9]?|100)'
    listing = re.escape(f'users/{OWNER}/packages')
    package = re.escape(f'users/{OWNER}/packages/container/')
    package += r'(?:hermione-backend|hermione-web)'
    return any(re.fullmatch(pattern, path) is not None for pattern in (
        listing + rf'\?package_type=container&per_page=100&page={page}',
        package,
        package + rf'/versions\?per_page=100&page={page}',
    ))


def api(path):
    job_token = os.environ.get('GH_TOKEN')
    read_token = os.environ.get('HERMIONE_PACKAGE_READ_TOKEN')
    if not job_token:
        raise PolicyError('GH_TOKEN is required; no anonymous fallback')
    token = read_token if read_token and is_package_metadata_path(path) else job_token
    request = urllib.request.Request('https://api.github.com/' + path, method='GET', headers={
        'Authorization': 'Bearer ' + token,
        'Accept': 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28',
    })
    opener = urllib.request.build_opener(NoRedirect())
    try:
        with opener.open(request, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        # Only the bounded standard message is retained; no headers/raw body.
        reason = safe_github_error_message(exc, path, token, job_token, read_token)
        detail = f'; GitHub message: {reason}' if reason else ''
        raise PolicyError(
            f'GitHub metadata request failed: HTTP {exc.code} ({path}){detail}'
        ) from None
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
                       and version + '-arm64' in (
                           v.get('metadata', {}).get('container', {}).get('tags', [])
                       )]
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
