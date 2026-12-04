#!/usr/bin/env python3
"""Report the newest pipeline in every project of a GitLab group."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import sys
import time
from urllib.parse import quote, urljoin
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError


def api_get(url: str, token: str):
    headers = {
        "PRIVATE-TOKEN": token,
        "Accept": "application/json",
        "User-Agent": "gitlab-group-pipeline-status-skill/1.0",
    }
    for attempt in range(4):
        req = Request(url, headers=headers)
        try:
            with urlopen(req, timeout=30) as response:
                payload = json.loads(response.read().decode("utf-8"))
                return payload, response.headers.get("Link", "")
        except HTTPError as exc:
            # Retry transient throttling/server errors only.
            if exc.code in (429, 500, 502, 503, 504) and attempt < 3:
                retry_after = exc.headers.get("Retry-After")
                time.sleep(float(retry_after) if retry_after else 2 ** attempt)
                continue
            body = exc.read().decode("utf-8", errors="replace")[:300]
            raise RuntimeError(f"GitLab API HTTP {exc.code}: {body}") from exc
        except URLError as exc:
            if attempt < 3:
                time.sleep(2 ** attempt)
                continue
            raise RuntimeError(f"GitLab API connection error: {exc.reason}") from exc
    raise RuntimeError("GitLab API request failed after retries")


def next_link(link_header: str):
    # GitLab uses RFC-style Link headers: <URL>; rel="next"
    for part in link_header.split(","):
        if 'rel="next"' in part:
            left = part.find("<")
            right = part.find(">", left + 1)
            if left >= 0 and right > left:
                return part[left + 1:right]
    return None


def list_projects(base: str, group: str, token: str, include_archived: bool):
    group_id = quote(group, safe="")
    params = "include_subgroups=true&with_shared=false&per_page=100&page=1"
    if not include_archived:
        params += "&archived=false"
    url = f"{base}/groups/{group_id}/projects?{params}"
    projects = []
    while url:
        data, link = api_get(url, token)
        if not isinstance(data, list):
            raise RuntimeError("Unexpected response while listing group projects")
        projects.extend(data)
        nxt = next_link(link)
        if nxt:
            url = urljoin(base + "/", nxt)
        else:
            # Fallback for instances that omit Link headers.
            if len(data) == 100:
                page = int(url.split("page=")[-1].split("&")[0]) + 1
                url = f"{base}/groups/{group_id}/projects?include_subgroups=true&with_shared=false&per_page=100&page={page}"
                if not include_archived:
                    url += "&archived=false"
            else:
                url = None
    return projects


def get_project_status(base: str, token: str, project: dict):
    project_id = project["id"]
    encoded_id = quote(str(project_id), safe="")
    url = f"{base}/projects/{encoded_id}/pipelines?order_by=id&sort=desc&per_page=1"
    name = project.get("path_with_namespace") or project.get("name") or str(project_id)
    try:
        data, _ = api_get(url, token)
        if not data:
            return {
                "project": name, "project_url": project.get("web_url"),
                "ref": "-", "pipeline": "-", "status": "no_pipeline",
                "created_at": None, "duration": None, "pipeline_url": None,
                "error": None,
            }
        p = data[0]
        # The pipeline list endpoint omits duration; only the single-pipeline endpoint returns it.
        duration = p.get("duration")
        if duration is None and p.get("id") is not None:
            try:
                detail, _ = api_get(f"{base}/projects/{encoded_id}/pipelines/{p['id']}", token)
                duration = detail.get("duration")
            except Exception:
                duration = None  # optional field: report "-" rather than failing the project
        return {
            "project": name, "project_url": project.get("web_url"),
            "ref": p.get("ref") or "-",
            "pipeline": p.get("iid") or p.get("id") or "-",
            "status": p.get("status") or "unknown",
            "created_at": p.get("created_at"),
            "duration": duration,
            "pipeline_url": p.get("web_url"),
            "error": None,
        }
    except Exception as exc:
        return {
            "project": name, "project_url": project.get("web_url"),
            "ref": "-", "pipeline": "-", "status": "error",
            "created_at": None, "duration": None, "pipeline_url": None,
            "error": str(exc),
        }


def fmt_duration(seconds):
    if seconds is None:
        return "-"
    seconds = int(seconds)
    minutes, secs = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}h {minutes}m"
    if minutes:
        return f"{minutes}m {secs}s"
    return f"{secs}s"


def markdown_report(group, results, total_projects):
    counts = {}
    for item in results:
        counts[item["status"]] = counts.get(item["status"], 0) + 1

    order = {
        "failed": 0,
        "running": 1, "pending": 1, "created": 1, "preparing": 1,
        "waiting_for_resource": 1, "waiting_for_callback": 1, "canceling": 1,
        "success": 2, "canceled": 3, "skipped": 3, "manual": 3,
        "scheduled": 3, "unknown": 4, "no_pipeline": 5, "error": 6,
    }
    results.sort(key=lambda x: (order.get(x["status"], 4), x["project"].lower()))

    print(f"# GitLab pipeline report: {group}\n")
    print(f"Projects scanned: **{total_projects}**  |  Results: **{len(results)}**\n")
    print("**Summary:** " + " · ".join(
        f"{status}: {count}" for status, count in sorted(counts.items())
    ) + "\n")
    print("| Project | Ref | Pipeline | Status | Duration | Created | Link |")
    print("|---|---|---:|---|---:|---|---|")
    for r in results:
        project = f"[{r['project']}]({r['project_url']})" if r.get("project_url") else r["project"]
        pipeline = str(r["pipeline"])
        if r.get("pipeline_url"):
            pipeline = f"[{pipeline}]({r['pipeline_url']})"
        created = (r.get("created_at") or "-").replace("|", "\\|")
        print(
            f"| {project} | {r['ref']} | {pipeline} | **{r['status']}** "
            f"| {fmt_duration(r['duration'])} | {created} | "
            f"{('[open](' + r['pipeline_url'] + ')') if r.get('pipeline_url') else '-'} |"
        )

    errors = [r for r in results if r["status"] == "error"]
    if errors:
        print("\n## Projects with lookup errors\n")
        for r in errors:
            print(f"- **{r['project']}**: {r['error']}")
    if counts.get("failed"):
        print("\n## Failed pipelines\n")
        for r in results:
            if r["status"] == "failed":
                print(f"- [{r['project']}]({r['pipeline_url']}) — ref `{r['ref']}`")
    if errors:
        print("\n> **Incomplete report:** one or more project pipeline lookups failed.")
    print()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("group", help="GitLab group path or numeric group ID")
    parser.add_argument("--include-archived", action="store_true")
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    args = parser.parse_args()

    base = os.getenv("GITLAB_URL", "").rstrip("/")
    token = os.getenv("GITLAB_TOKEN")
    if not base or not token:
        parser.error("Set GITLAB_URL and GITLAB_TOKEN environment variables.")
    if not base.startswith("https://"):
        parser.error("GITLAB_URL must use HTTPS.")
    # GITLAB_URL is the instance root (https://gitlab.example.com); the REST API lives under /api/v4.
    if not base.endswith("/api/v4"):
        base += "/api/v4"

    try:
        projects = list_projects(base, args.group, token, args.include_archived)
    except Exception as exc:
        print(f"ERROR: cannot list group projects: {exc}", file=sys.stderr)
        return 2

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futures = [
            pool.submit(get_project_status, base, token, project)
            for project in projects
        ]
        results = [future.result() for future in concurrent.futures.as_completed(futures)]

    if args.format == "json":
        print(json.dumps({
            "group": args.group,
            "projects_scanned": len(projects),
            "results": sorted(results, key=lambda x: x["project"].lower()),
        }, indent=2, ensure_ascii=False))
    else:
        markdown_report(args.group, results, len(projects))

    return 1 if any(r["status"] == "error" for r in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
