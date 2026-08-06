import dataclasses
import sys

sys.path.insert(0, 'C:\\Users\\qyu\\Desktop\\Traceextracter')

import workbench_server as ws
from jira_client import (
    JiraIssueReference,
    JiraXrayTestRun,
    _fetch_xray_test_rows_for_reference,
    _request_json,
    load_saved_jira_credentials,
    resolve_issue_references,
)

_cache = {}


def _filtered_runs(issue_key, base_url, username, token):
    cache_key = (base_url, issue_key)
    if cache_key in _cache:
        return _cache[cache_key]
    ref = JiraIssueReference(base_url=base_url, issue_key=issue_key)
    rows = _fetch_xray_test_rows_for_reference(ref, username, token, 120)
    runs = []
    for row in rows:
        detail = _request_json(
            "GET",
            f"{base_url}/rest/raven/1.0/api/testrun/{row.get('id')}",
            username,
            token,
            120,
        )
        if str(detail.get("executedBy", "")).casefold() != "qiliangyupartner":
            continue
        runs.append(
            JiraXrayTestRun(
                test_execution_key=issue_key,
                test_key=str(detail.get("testKey", "")).upper(),
                test_run_id=str(detail.get("id", "")),
                status=str(detail.get("status", "")).upper(),
                rank=row.get("rank"),
                archived=row.get("archived"),
            )
        )
    _cache[cache_key] = tuple(runs)
    return _cache[cache_key]


_original_summary = ws.fetch_test_summary


def _summary(*args, **kwargs):
    result = _original_summary(*args, **kwargs)
    runs = _filtered_runs(result.reference.issue_key, result.reference.base_url, kwargs["username"], kwargs["password_or_token"])
    counts = {}
    for run in runs:
        counts[run.status] = counts.get(run.status, 0) + 1
    return dataclasses.replace(
        result,
        total=len(runs),
        passed=sum(counts.get(s, 0) for s in ("PASS", "PASSED")),
        failed=sum(counts.get(s, 0) for s in ("FAIL", "FAILED")),
        aborted=sum(counts.get(s, 0) for s in ("ABORT", "ABORTED")),
        blocked=sum(counts.get(s, 0) for s in ("BLOCK", "BLOCKED")),
    )


def _runs(test_execution_link, username, password_or_token, timeout_seconds=30):
    ref = resolve_issue_references(test_execution_link, issue_link_hint=test_execution_link)[0]
    return _filtered_runs(ref.issue_key, ref.base_url, username, password_or_token)


ws.fetch_test_summary = _summary
ws.fetch_xray_test_runs = _runs
_original_prepare = ws.prepare_test_doku


def _prepare(payload, **kwargs):
    result = _original_prepare(payload, **kwargs)
    draft = ws.TEST_DOKU_DRAFT
    if draft:
        raw = str(draft.get("fields", {}).get("abortedList", ""))
        numbered = []
        for ordinal, line in enumerate(raw.splitlines(), 1):
            cells = line.split("\t")
            if cells and cells[0].strip():
                cells[0] = f"{ordinal}. {cells[0].strip()}"
            numbered.append("\t".join(cells))
        value = "\n".join(numbered)
        draft["fields"]["abortedList"] = value
        draft["evidence"]["abortedList"] = value
        result["fields"]["abortedList"] = value
        result["evidence"]["abortedList"] = value
    return result


ws.prepare_test_doku = _prepare
username, token = load_saved_jira_credentials(ws.TRACEEXTRACTER_ROOT)
if not token:
    raise SystemExit("No saved Jira token")
server = ws.ThreadingHTTPServer((ws.DEFAULT_HOST, ws.DEFAULT_PORT), ws.WorkbenchHandler)
server.serve_forever()




