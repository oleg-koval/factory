"""Read GitHub's required checks for the recorded pull request head."""

import json
import re
import subprocess
from datetime import datetime, timezone
from urllib.parse import quote

PR_URL = re.compile(r"https://github\.com/([\w.-]+)/([\w.-]+)/pull/([1-9][0-9]*)/?", re.ASCII)
QUERY = """
query($owner: String!, $repo: String!, $number: Int!, $cursor: String) {
  repository(owner: $owner, name: $repo) {
    nameWithOwner
    pullRequest(number: $number) {
      number headRefOid state mergedAt baseRefName
      baseRef { branchProtectionRule { requiredStatusCheckContexts } }
      commits(last: 1) {
        pageInfo { hasNextPage }
        nodes { commit { oid statusCheckRollup { contexts(first: 100, after: $cursor) {
          pageInfo { hasNextPage endCursor }
          nodes {
            ... on CheckRun { name isRequired(pullRequestNumber: $number) status conclusion detailsUrl }
            ... on StatusContext { context isRequired(pullRequestNumber: $number) state targetUrl }
          }
        } } } }
      }
    }
  }
}
"""
PR_QUERY = """
query($owner: String!, $repo: String!, $number: Int!) {
  repository(owner: $owner, name: $repo) {
    nameWithOwner
    pullRequest(number: $number) { number headRefOid state mergedAt baseRefName }
  }
}
"""
PR_FIELDS = ("headRefOid", "baseRefName", "state", "mergedAt")
SUCCESS = {"SUCCESS", "NEUTRAL", "SKIPPED"}
PENDING = {"EXPECTED", "PENDING", "QUEUED", "IN_PROGRESS", "WAITING", "REQUESTED"}
FAILURE = {"ACTION_REQUIRED", "ERROR", "FAILURE", "STALE", "STARTUP_FAILURE", "TIMED_OUT"}


def read_gh(*args: str):
    try:
        result = subprocess.run(
            ["gh", "api", "--hostname", "github.com", *args],
            check=True, capture_output=True, timeout=30,
        )
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        raise ValueError("GitHub evidence unavailable through authenticated gh") from error


def required_contexts(repository, pr, expected_base):
    if pr["baseRef"] is None:
        raise ValueError("PR base ref unavailable")
    classic = pr["baseRef"]["branchProtectionRule"]
    if pr["baseRefName"] != expected_base:
        raise ValueError(f"PR base mismatch: expected {expected_base!r}, observed {pr['baseRefName']!r}")
    branch = quote(pr["baseRefName"], safe="")
    try:
        rules = read_gh(f"repos/{repository}/rules/branches/{branch}?per_page=100", "--paginate", "--slurp")
    except ValueError as error:
        raise ValueError("effective branch rules unavailable: check gh access to the base branch") from error
    try:
        names = classic["requiredStatusCheckContexts"] if classic is not None else []
        if not isinstance(names, list):
            raise TypeError
        expected = set(names)
        if not isinstance(rules, list) or not rules or not all(isinstance(page, list) for page in rules):
            raise TypeError
        for page in rules:
            for rule in page:
                kind = rule["type"]
                if not isinstance(kind, str) or not kind.strip():
                    raise TypeError
                if kind == "required_status_checks":
                    checks = rule["parameters"]["required_status_checks"]
                    if not isinstance(checks, list):
                        raise TypeError
                    expected.update(check["context"] for check in checks)
                elif kind == "workflows":
                    raise ValueError("required workflow coverage cannot be verified from status checks")
        if any(not isinstance(name, str) or not name.strip() for name in expected):
            raise TypeError
    except (KeyError, TypeError) as error:
        raise ValueError("effective branch rules unavailable: verify GitHub returned valid rules") from error
    return expected


def check_verdict(contexts, expected):
    if contexts["pageInfo"]["hasNextPage"] is not False:
        raise ValueError("required-check evidence incomplete")
    checks = {}
    for row in contexts["nodes"]:
        if row["isRequired"] is False:
            continue
        if row["isRequired"] is not True:
            raise ValueError("required-check classification unavailable")
        name = row.get("name") or row["context"]
        if name in checks:
            raise ValueError(f"ambiguous required check {name!r}")
        status = row.get("status")
        state = row["conclusion"] if status == "COMPLETED" else status or row["state"]
        checks[name] = {"state": state, "url": row.get("detailsUrl") or row.get("targetUrl")}
    if not expected and not checks:
        raise ValueError("no required status checks configured: ask the owner to require a check on the base branch")
    if checks.keys() != expected:
        raise ValueError("missing or ambiguous required-check evidence")
    values = {check["state"] for check in checks.values()}
    if not values <= SUCCESS | PENDING | FAILURE:
        raise ValueError("cancelled or ambiguous required-check evidence")
    verdict = "failing" if values & FAILURE else "pending" if values & PENDING else "green"
    return verdict, checks


def observe(owner, repo, number, head, expected_base):
    repository = f"{owner}/{repo}"
    def page(query=QUERY, cursor=None):
        args = ["graphql", "-f", f"query={query}", "-f", f"owner={owner}",
                "-f", f"repo={repo}", "-F", f"number={number}"]
        if cursor:
            args += ["-f", f"cursor={cursor}"]
        response = read_gh(*args)
        if not isinstance(response, dict) or response.get("errors"):
            raise ValueError("GitHub GraphQL response incomplete")
        data = response["data"]["repository"]
        pr = data["pullRequest"]
        if data["nameWithOwner"].lower() != repository.lower() or pr["number"] != number:
            raise ValueError("GitHub reported a different repository or PR number")
        return pr

    pr = page()
    receipt = dict(repository=repository, number=number, head=pr["headRefOid"],
                   verdict="unavailable", observedAt=datetime.now(timezone.utc).isoformat(),
                   state=pr["state"], mergedAt=pr["mergedAt"])
    try:
        if receipt["head"] != head:
            raise ValueError(f"PR head mismatch: expected {head}, observed {receipt['head']}")
        commits = pr["commits"]["nodes"]
        if len(commits) != 1 or commits[0]["commit"]["oid"] != head:
            raise ValueError("required-check evidence is not bound to the recorded head")
        rollup = commits[0]["commit"]["statusCheckRollup"]
        contexts = rollup["contexts"] if rollup is not None else {"nodes": [], "pageInfo": {"hasNextPage": False}}
        nodes = list(contexts["nodes"])
        seen_cursors = set()
        while contexts["pageInfo"]["hasNextPage"] is True:
            cursor = contexts["pageInfo"].get("endCursor")
            if not isinstance(cursor, str) or not cursor or cursor in seen_cursors:
                raise ValueError("required-check pagination did not advance")
            seen_cursors.add(cursor)
            next_pr = page(cursor=cursor)
            next_commits = next_pr["commits"]["nodes"]
            if (any(next_pr[field] != pr[field] for field in PR_FIELDS) or len(next_commits) != 1
                    or next_commits[0]["commit"]["oid"] != head):
                raise ValueError("PR changed during required-check pagination")
            contexts = next_commits[0]["commit"]["statusCheckRollup"]["contexts"]
            nodes.extend(contexts["nodes"])
        expected = required_contexts(repository, pr, expected_base)
        verdict, checks = check_verdict({"pageInfo": contexts["pageInfo"], "nodes": nodes}, expected)
        confirmed = page(PR_QUERY)
        if any(confirmed[field] != pr[field] for field in PR_FIELDS):
            raise ValueError("PR changed before the delivery verdict could be confirmed")
        receipt.update(verdict=verdict, checks=checks, observedAt=datetime.now(timezone.utc).isoformat())
    except (KeyError, TypeError, ValueError) as error:
        receipt["error"] = str(error) if isinstance(error, ValueError) else "required-check evidence unavailable"
    return receipt
