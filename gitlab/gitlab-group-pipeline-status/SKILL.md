---
name: gitlab-group-pipeline-status
description: List and summarize the latest CI/CD pipeline status for every project in a GitLab group, including nested subgroups. Use when asked for group-wide pipeline health, failed pipelines, or project pipeline inventory.
---

# GitLab Group Pipeline Status

## Purpose

Produce a group-wide CI/CD status report for all projects in a GitLab group.

## When to use

Use this skill when the user asks to:
- list pipeline status for a GitLab group;
- identify failed, running, pending, canceled, or missing pipelines;
- compare CI health across projects or subgroups.

## Configuration and security

The helper script requires:
- `GITLAB_URL`: GitLab base URL, for example `https://gitlab.example.com`;
- `GITLAB_TOKEN`: a personal, project, or group access token with `read_api` access.

Never ask the user to paste a token into the conversation. Do not print, log, or include the token in reports. Prefer a secret manager or environment variable. Use HTTPS and do not disable TLS certificate verification.

## Execution

Clear `NO_PROXY` for the command only (do not change it globally):

```bash
NO_PROXY= no_proxy= python scripts/group_pipeline_status.py GROUP_PATH
```

Example:

```bash
NO_PROXY= no_proxy= python scripts/group_pipeline_status.py [gitlab_group]
```

Optional arguments:

```bash
python scripts/group_pipeline_status.py [gitlab_group] --include-archived
python scripts/group_pipeline_status.py [gitlab_group] --format json
python scripts/group_pipeline_status.py [gitlab_group] --workers 8
```

The script uses the GitLab REST API v4. It:
1. Lists projects with `GET /groups/:id/projects`, `include_subgroups=true`, and pagination.
2. Queries each project's pipeline list ordered by descending pipeline ID, retrieving one record.
3. Reports projects with no pipeline separately from API errors.
4. Produces a Markdown table and summary, or JSON when requested.

The default report excludes archived projects and projects shared into the group. Use `--include-archived` to include archived projects. Nested subgroup projects are included by default.

## Meaning of "latest"

By default, "latest pipeline" means the most recently created pipeline in the project, regardless of branch or tag. It does **not** mean the latest pipeline on the default branch.

If the user explicitly asks for the latest pipeline on the default branch, query the project's default branch using `GET /projects/:id/pipelines/latest` with the `ref` parameter set to the default branch. Do not silently substitute this definition.

## Reporting rules

Include:
- project full path;
- branch/tag (`ref`);
- pipeline IID/ID;
- status;
- creation time;
- duration, when available;
- pipeline URL.

Summarize counts for `success`, `failed`, `running`, `pending`, `canceled`, `skipped`, `manual`, `created`, `scheduled`, `unknown`, `no_pipeline`, and `error`.

Treat `failed` as unhealthy. Treat `running`, `pending`, `created`, `preparing`, `waiting_for_resource`, `waiting_for_callback`, and `canceling` as in progress. Do not classify `manual` or `skipped` as success. Do not classify API errors as "no pipeline".

Sort failed projects first, then in-progress projects, then other statuses, and finally projects with no pipeline or errors.

If one project's request fails, retain the other results and mark that project `error` with a concise reason. Never claim the report is complete if any project lookup failed.

## Agent response

Present:
1. Group name and number of projects scanned.
2. Counts by status.
3. A table with project, ref, pipeline, status, duration, and URL.
4. A short list of failed projects and API errors, if any.

Do not expose tokens or sensitive response headers. If the script cannot run because configuration is missing, explain which environment variable is missing and how to configure it.
