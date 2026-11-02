# Connectors

Every connector is optional. Alfred works with none of them enabled.

`config.yaml`'s `connectors:` block is the switch. First run (`routines/boot.md`) detects
what is available and writes it. `/setup` changes it later.

```yaml
connectors:
  claude:   { enabled: true }
  github:   { enabled: true,  login: "your-handle", org: "your-org", repos: [your-repo] }
  jira:     { enabled: true,  base_url: "https://your-org.atlassian.net", project_keys: [PROJ] }
  slack:    { enabled: false }
  calendar: { enabled: true,  via: "glean" }
  email:    { enabled: false, via: "" }
  search:   { enabled: true,  provider: "glean" }
```

## The switch really gates

A disabled connector is never read.

- In code, `bin/collectors.py` and `bin/track.py` skip `github`, `jira` and `claude`
  when they are off. The digest lists them under `disabled`. They record no failure and
  move no watermark. `bin/collectors.py --day` skips the GitHub events feed when `github`
  is off.
- In the routines, every Slack, email, calendar and search step checks its
  `enabled` flag first and skips silently.

A sweep with no connectors enabled still runs. It reads nothing outside the repo.

## How to use this directory

Read `connectors/<name>.md` the first time you need that connector in a session. Each
file carries the exact invocations and the non-obvious failure modes. Reading on demand
keeps them out of context for owners who don't use them.

## Read freely, ask before writing

AGENTS.md rule 6 governs all of these. Query whenever useful. Any outbound write needs
the owner's explicit yes first, with the exact change shown to them. Creating an issue,
commenting on a PR and sending a message are all outbound writes. A loop job never makes
one. It creates a task for the owner.

## Adding a connector

Write `connectors/<name>.md` in the shape of the existing ones: what it is, how it
authenticates, the exact commands, the gotchas. Add it to the `connectors:` block in
`config.yaml` and to the table in `AGENTS.md`. Gate every routine step that uses it on
its `enabled` flag.
