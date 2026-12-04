# GitLab Group Pipeline Status Skill

## Quick start

```bash
# Linux/macOS
export GITLAB_URL="https://gitlab.example.com"
export GITLAB_TOKEN="<read_api-token>"

# Windows PowerShell
$env:GITLAB_URL = "https://gitlab.example.com"
$env:GITLAB_TOKEN = "<read_api-token>"

python scripts/group_pipeline_status.py [group]
```

No third-party Python packages are required. The script uses Python's standard library.

See `SKILL.md` for the agent instructions and reporting semantics.
