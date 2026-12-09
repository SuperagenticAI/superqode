"""Reviewed issue import and status updates for project-scoped delivery."""

from pathlib import Path
import re
from urllib.parse import urlsplit

from . import milestones
from .maintenance import assert_enabled
from .snapshot import canonical, digest

GITHUB_ISSUE = re.compile(
    r"https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/issues/([1-9][0-9]*)"
)
LINEAR_KEY = re.compile(r"[A-Z][A-Z0-9]{1,15}-[1-9][0-9]{0,9}")
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
LINEAR_URL = "https://api.linear.app/graphql"
BODY_LIMIT = 4000


def _linear_target(value):
    try:
        link = urlsplit(value)
    except ValueError:
        return None
    match = re.fullmatch(r"/([a-z0-9-]+)/issue/([A-Za-z0-9-]+)(?:/[^/]+)?/?", link.path)
    if link.scheme != "https" or link.netloc != "linear.app" or not match:
        return None
    workspace, identity = match.groups()
    return (workspace, identity) if LINEAR_KEY.fullmatch(identity) else None


def _github_scope(root):
    from .compiler import _git

    try:
        url = _git(root, "config", "--get", "remote.origin.url").removesuffix(".git")
    except ValueError:
        raise ValueError(
            "Configure this project's GitHub origin before importing its issues"
        ) from None
    match = re.fullmatch(
        r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)",
        url,
    )
    if not match:
        raise ValueError("This project needs a GitHub origin")
    return match[1].lower()


def github(root, path, *, method="GET", body=None, token=""):
    import json
    import os
    import subprocess

    command = ["gh", "api", "--hostname", "github.com", "--method", method, path]
    env = {**os.environ, "GH_PROMPT_DISABLED": "1", "GH_NO_UPDATE_NOTIFIER": "1"}
    if token:
        env["GH_TOKEN"] = token
    if body is not None:
        command.extend(["--input", "-"])
    try:
        result = subprocess.run(
            command,
            cwd=root,
            env=env,
            text=True,
            capture_output=True,
            input=canonical(body) if body is not None else None,
            timeout=20,
            check=True,
        )
        if len(result.stdout) > 2_000_000:
            raise ValueError("Large response")
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        raise ValueError(
            "GitHub request failed. Check the GitHub CLI connection and repository permissions."
        ) from None


def linear(query, variables, credential):
    import os
    import httpx

    token = credential or os.environ.get("LINEAR_API_KEY", "")
    if (
        not isinstance(token, str)
        or not 1 <= len(token) <= 1024
        or any(ch in token for ch in "\r\n")
    ):
        raise ValueError("Supply a Linear API key for this action")
    try:
        with httpx.Client(timeout=15, follow_redirects=False, trust_env=False) as client:
            response = client.post(
                LINEAR_URL,
                headers={"Authorization": token},
                json={"query": query, "variables": variables},
            )
            response.raise_for_status()
            if len(response.content) > 2_000_000:
                raise ValueError("Large response")
            data = response.json()
        if not isinstance(data.get("data"), dict) or data.get("errors"):
            raise ValueError("Invalid GraphQL response")
        return data["data"]
    except (httpx.HTTPError, ValueError, AttributeError):
        raise ValueError(
            "Linear request failed. Check the API key and issue permissions."
        ) from None


def inspect_issue(root, url, *, credential=""):
    """Pull a single exact issue for review. Nothing is admitted or stored."""
    root = Path(root).resolve()
    if not isinstance(url, str) or not 1 <= len(url.strip()) <= 500:
        raise ValueError("Enter a GitHub or Linear issue URL")
    url = url.strip()
    if match := GITHUB_ISSUE.fullmatch(url):
        repo, number = "/".join(match.groups()[:2]), match[3]
        if repo.lower() != _github_scope(root):
            raise ValueError("Choose an issue in this project's GitHub repository")
        value = github(root, f"repos/{repo}/issues/{number}")
        returned = GITHUB_ISSUE.fullmatch(str(value.get("html_url", "")))
        if not returned or returned[0].lower() != url.lower() or "pull_request" in value:
            raise ValueError("GitHub did not return the requested issue")
        issue = {"provider": "github", "id": number, "scope": repo, "url": returned[0]}
        title, body = value.get("title"), value.get("body") or ""
    elif target := _linear_target(url):
        workspace, key = target
        value = (
            linear(
                "query Issue($key:String!){issue(id:$key){id identifier title description url}}",
                {"key": key},
                credential,
            ).get("issue")
            or {}
        )
        if (
            _linear_target(str(value.get("url", ""))) != (workspace, key)
            or value.get("identifier") != key
            or not UUID.fullmatch(str(value.get("id", "")))
        ):
            raise ValueError("Linear did not return the requested workspace issue")
        issue = {"provider": "linear", "id": value["id"], "scope": workspace, "url": value["url"]}
        title, body = value.get("title"), value.get("description") or ""
    else:
        raise ValueError("Use a GitHub issue or Linear issue URL")
    if not isinstance(title, str) or not title.strip() or not isinstance(body, str):
        raise ValueError("The issue has no usable task description")
    return {
        **issue,
        "title": title[:120],
        "body": body[:BODY_LIMIT],
        "truncated": len(body) > BODY_LIMIT,
    }


def preview_update(root, identity):
    milestone = milestones.load_milestone(root, identity)
    url = milestone["link"]
    if not (GITHUB_ISSUE.fullmatch(url) or _linear_target(url)):
        raise ValueError("Link a GitHub or Linear issue first")
    # Titles and WorkOrder goals can hold private prose. Publish the fixed status
    # heading and structural receipt references only.
    text = milestones.status_update(root, identity, include_title=False)["text"]
    preview = {"milestone": identity, "destination": url, "body": text}
    return {**preview, "digest": digest(canonical(preview))}


def _github_comment(root, target, marker, body):
    base = f"repos/{target['scope']}/issues"
    viewer = github(root, "user").get("id")
    if type(viewer) is not int:
        raise ValueError("Use an authenticated GitHub user to post issue updates")
    for page in range(1, 6):
        rows = github(root, f"{base}/{target['id']}/comments?per_page=50&page={page}")
        if not isinstance(rows, list):
            raise ValueError("GitHub did not return issue comments")
        for row in rows:
            if (
                marker in (row.get("body") or "")
                and type(row.get("id")) is int
                and (row.get("user") or {}).get("id") == viewer
            ):
                if row["body"] == body:
                    return
                github(root, f"{base}/comments/{row['id']}", method="PATCH", body={"body": body})
                return
        if len(rows) < 50:
            github(root, f"{base}/{target['id']}/comments", method="POST", body={"body": body})
            return
    raise ValueError("This issue has too many comments to safely find the previous status update")


def _linear_comment(target, marker, body, credential):
    viewer = (linear("query Viewer{viewer{id}}", {}, credential).get("viewer") or {}).get("id")
    if not UUID.fullmatch(str(viewer or "")):
        raise ValueError("Use an authenticated Linear user to post issue updates")
    cursor = None
    for _ in range(5):
        data = linear(
            "query Comments($id:String!,$cursor:String){issue(id:$id){comments(first:50,after:$cursor)"
            "{nodes{id body user{id}} pageInfo{hasNextPage endCursor}}}}",
            {"id": target["id"], "cursor": cursor},
            credential,
        )
        comments = (data.get("issue") or {}).get("comments")
        if not isinstance(comments, dict):
            raise ValueError("Linear did not return issue comments")
        for row in comments.get("nodes", ()):
            if (
                marker in (row.get("body") or "")
                and UUID.fullmatch(str(row.get("id", "")))
                and (row.get("user") or {}).get("id") == viewer
            ):
                if row["body"] == body:
                    return
                result = linear(
                    "mutation Update($id:String!,$body:String!){commentUpdate(id:$id,input:{body:$body}){success}}",
                    {"id": row["id"], "body": body},
                    credential,
                )
                if (result.get("commentUpdate") or {}).get("success") is not True:
                    raise ValueError("Linear did not update the issue status")
                return
        info = comments.get("pageInfo") or {}
        cursor = info.get("endCursor")
        if not info.get("hasNextPage"):
            result = linear(
                "mutation Create($id:String!,$body:String!){commentCreate(input:{issueId:$id,body:$body}){success}}",
                {"id": target["id"], "body": body},
                credential,
            )
            if (result.get("commentCreate") or {}).get("success") is not True:
                raise ValueError("Linear did not post the issue status")
            return
        if not cursor:
            break
    raise ValueError("This issue has too many comments to safely find the previous status update")


def publish_update(root, identity, *, expected, confirmed, credential=""):
    if confirmed is not True or not expected:
        raise ValueError("Review and confirm the issue status update")
    root = Path(root).resolve()
    assert_enabled(root)
    with milestones.ownership(root):
        preview = preview_update(root, identity)
        if preview["digest"] != expected:
            raise ValueError("Issue or status changed. Preview the update again.")
        target = inspect_issue(root, preview["destination"], credential=credential)
        marker = f"<!-- superqode-factory:{identity} -->"
        body = preview["body"] + "\n\n" + marker
        if target["provider"] == "github":
            _github_comment(root, target, marker, body)
        else:
            _linear_comment(target, marker, body, credential)
    return {"destination": target["url"], "published_digest": expected}
