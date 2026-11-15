#!/usr/bin/env python3
"""One bounded read-only GHCR metadata comparison; never authorizes publication."""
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
OLD_API = '2022-11-28'
NEW_API = '2026-03-10'
LIST = f'users/{OWNER}/packages?package_type=container'
REPO_PATH = f'repos/{REPOSITORY}'
PROBES = (
    ('user-defaults', LIST, OLD_API),
    ('user-page30', LIST + '&per_page=30&page=1', OLD_API),
    ('user-page100', LIST + '&per_page=100&page=1', OLD_API),
    ('user-page100-new-api', LIST + '&per_page=100&page=1', NEW_API),
    ('selected-backend', f'users/{OWNER}/packages/container/hermione-backend', OLD_API),
    ('authenticated-user-defaults', 'user/packages?package_type=container', OLD_API),
)
PACKAGE_ALLOWED = frozenset((path, version) for _, path, version in PROBES)
ALLOWED = PACKAGE_ALLOWED | {(REPO_PATH, OLD_API)}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def message_only(payload, token, read_token=None):
    message = payload.get('message') if isinstance(payload, dict) else None
    if not isinstance(message, str):
        return None
    secrets = {value for value in (token, read_token) if value}
    for secret in sorted(secrets, key=len, reverse=True):
        message = message.replace(secret, '[REDACTED]')
    message = re.sub(r'(?:github_pat_|gh[pousr]_)[A-Za-z0-9_]+', '[REDACTED]', message)
    message = re.sub(r'(?i)\b(?:bearer|basic)\s+\S+', '[REDACTED]', message)
    message = ' '.join(''.join(c if 32 <= ord(c) < 127 else ' ' for c in message).split())
    return message[:512] or None


def read_json(response, limit):
    try:
        body = response.read(limit + 1)
        return json.loads(body) if len(body) <= limit else None
    except Exception:
        # Diagnostics cannot expose an arbitrary exception or error body.
        return None


def request(path, version, token, read_token=None):
    if (path, version) not in ALLOWED or not token:
        raise ValueError('Request outside fixed diagnostic allowlist')
    credential = read_token if read_token and (path, version) in PACKAGE_ALLOWED else token
    req = urllib.request.Request('https://api.github.com/' + path, method='GET', headers={
        'Authorization': 'Bearer ' + credential,
        'Accept': 'application/vnd.github+json',
        'X-GitHub-Api-Version': version,
    })
    opener = urllib.request.build_opener(NoRedirect())
    try:
        with opener.open(req, timeout=15) as response:
            limit = 1024 * 1024 if response.status == 200 else 4096
            return response.status, read_json(response, limit)
    except urllib.error.HTTPError as exc:
        with exc:
            return exc.code, read_json(exc, 4096)
    except (OSError, urllib.error.URLError):
        return None, None


def guard_local(revision):
    return (
        os.environ.get('GITHUB_EVENT_NAME') == 'workflow_dispatch'
        and os.environ.get('GITHUB_REPOSITORY', '').lower() == REPOSITORY
        and os.environ.get('GITHUB_REPOSITORY_OWNER', '').lower() == OWNER
        and os.environ.get('GITHUB_ACTOR', '').lower() == OWNER
        and re.fullmatch(r'[a-f0-9]{40}', revision) is not None
        and os.environ.get('GITHUB_SHA') == revision
    )


def selected_metadata(rows):
    selected = []
    valid = all(isinstance(row, dict) for row in rows)
    for row in rows:
        if not isinstance(row, dict) or row.get('name') not in PACKAGES:
            continue
        owner = row.get('owner')
        login = owner.get('login') if isinstance(owner, dict) else None
        personal = (isinstance(login, str) and login.lower() == OWNER
                    and owner.get('type') == 'User')
        visibility = row.get('visibility')
        visibility = visibility if visibility in ('private', 'public', 'internal') else None
        count = row.get('version_count')
        count = count if type(count) is int and count >= 0 else None
        selected.append({'package': row['name'], 'personal_owner_verified': personal,
                         'visibility': visibility, 'version_count': count})
        valid = (valid and personal and visibility == 'private'
                 and row.get('package_type') == 'container')
    return selected, valid


def probe_results(token, read_token=None):
    results = []
    valid = True
    for name, path, version in PROBES:
        status, payload = request(path, version, token, read_token)
        row = {'probe': name, 'api_version': version, 'http_status': status}
        if status != 200:
            row['github_message'] = message_only(payload, token, read_token)
            valid = False
        else:
            direct = name == 'selected-backend'
            rows = [payload] if direct else payload
            if not isinstance(rows, list):
                row['metadata_valid'] = False
                valid = False
            else:
                selected, metadata_valid = selected_metadata(rows)
                if direct:
                    metadata_valid = (metadata_valid and len(selected) == 1
                                      and selected[0]['package'] == 'hermione-backend')
                row.update(returned_item_count=len(rows), selected_packages=selected,
                           metadata_valid=metadata_valid)
                valid = valid and metadata_valid
        results.append(row)
    return results, valid


def run(revision, token, read_token=None):
    report = {'diagnostic_only': True, 'guard_passed': False, 'probes': []}
    if not guard_local(revision) or not token:
        return report, 1
    status, repo = request(REPO_PATH, OLD_API, token)
    if status != 200:
        report.update(guard_http_status=status,
                      guard_github_message=message_only(repo, token, read_token))
        return report, 1
    owner = repo.get('owner') if isinstance(repo, dict) else None
    login = owner.get('login') if isinstance(owner, dict) else None
    full_name = repo.get('full_name') if isinstance(repo, dict) else None
    if (not isinstance(login, str) or login.lower() != OWNER or owner.get('type') != 'User'
            or repo.get('private') is not True or not isinstance(full_name, str)
            or full_name.lower() != REPOSITORY):
        return report, 1
    report.update(guard_passed=True, source_revision=revision)
    report['package_credential'] = 'personal-read-secret' if read_token else 'job-token'
    report['probes'], valid = probe_results(token, read_token)
    return report, 0 if valid else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--revision', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    report, status = run(args.revision, os.environ.get('GH_TOKEN'),
                         os.environ.get('HERMIONE_PACKAGE_READ_TOKEN'))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))
    raise SystemExit(status)


if __name__ == '__main__':
    main()
