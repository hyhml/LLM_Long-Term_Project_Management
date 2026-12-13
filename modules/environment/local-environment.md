# Private machine profile

The profile is machine-local framework state, not project state. Its path is `private/local-environment.json` relative to this framework skill.

## Native startup

One installation per environment uses the same runtime files. Use PowerShell `& "<manager>\run.cmd" environment_profile initialize --approved` or WSL `sh "<manager>/run" environment_profile initialize --approved` only after the approval below. Ordinary startup probes the saved executable, then py -3 / python / python3 on Windows or python3 / python on WSL. This does not initialize the profile. Scripts run with Python 3.10+ and UTF-8. An approved profile save also stores a machine-only interpreter hint in private/python-nt.txt or private/python-posix.txt. Keep both hints private. An unavailable interpreter falls back to discovery without rewriting the profile.

## First run

Explain that the purpose is to select tools the skill can use. State that the bounded scan checks minimal platform compatibility, known command availability, installed skill names, and locally discoverable model names; it does not read credentials, arbitrary file contents, unrelated paths, or perform a broad hardware inventory.

After one user approval, run:

```bash
python modules/environment/environment_profile.py initialize --approved
```

This single operation discovers the bounded scope and privately saves `private/local-environment.json`. Report the result without asking for a second save approval. Command presence is discovered capability, not proof that credentials, network access, permissions, or a usable model are available.

Detection is advisory. A command being present does not prove that credentials, network access, permissions, or a usable model are available.

## Updates

Update the profile only on the user's instruction. The legacy `detect` and `save --input` commands remain available for diagnostics and explicit edits. Increase `profile_revision` on every accepted update.

Project skills may read this file at runtime to select tools. They must not copy it into project state, commits, logs, or `.llmpack` exports. A handoff may include a minimal sanitized execution summary listing only capabilities actually used.
