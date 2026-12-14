#!/usr/bin/env python3
"""Retry an unchanged daily candidate only if Build has not succeeded for it."""

import argparse
import json
import re
import subprocess


def gh(*args):
    result = subprocess.run(['gh', *args], check=True, capture_output=True, text=True)
    return result.stdout


def branch_sha(repository, branch):
    ref = json.loads(gh('api', f'repos/{repository}/git/ref/heads/{branch}'))
    sha = ref['object']['sha']
    if not re.fullmatch(r'[0-9a-f]{40}', sha):
        raise ValueError('The candidate branch has no valid commit SHA.')
    return sha


def retry(repository, branch, *, dry_run=False):
    if branch not in ('daily', 'daily-master'):
        raise ValueError('Only generated daily branches may be retried.')
    sha = branch_sha(repository, branch)
    pages = json.loads(gh(
        'api', '--method', 'GET', '--paginate', '--slurp',
        f'repos/{repository}/actions/workflows/build.yml/runs',
        '-f', f'branch={branch}', '-f', f'head_sha={sha}', '-f', 'per_page=100',
    ))
    runs = [run for page in pages for run in page['workflow_runs']]
    matching = [run for run in runs if (
        run['head_branch'] == branch and run['head_sha'] == sha
        and run['event'] in ('push', 'workflow_dispatch')
    )]
    if any(run['status'] == 'completed' and run['conclusion'] == 'success'
           for run in matching):
        return f'{branch} at {sha} already has a successful Build; skipping rebuild.'
    if any(run['status'] != 'completed' for run in matching):
        return f'{branch} at {sha} already has an active Build; skipping dispatch.'
    if not pages or len(runs) < pages[0]['total_count']:
        raise ValueError('Build history is incomplete; refusing an automatic rebuild.')
    # A candidate pushed after the history query gets its own push-triggered Build.
    if branch_sha(repository, branch) != sha:
        return f'{branch} advanced during the history check; skipping dispatch.'
    if dry_run:
        return f'Would retry Build for {branch} at {sha}; no successful or active Build.'
    gh('workflow', 'run', 'build.yml', '--repo', repository, '--ref', branch)
    return f'Requested Build for {branch} at {sha}; no successful or active Build.'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', required=True)
    parser.add_argument('--branch', required=True, choices=('daily', 'daily-master'))
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    try:
        print(retry(args.repo, args.branch, dry_run=args.dry_run))
    except (subprocess.CalledProcessError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f'Unable to check candidate Build history: {error}\n')


if __name__ == '__main__':
    main()
