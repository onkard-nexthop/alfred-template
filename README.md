# Alfred

Alfred is a personal planning and note-taking assistant that runs as Claude Code inside a
git repo. It keeps your tasks, project pages, notes on people and a daily activity report
as plain Markdown on your machine. Claude sweeps the systems you connect, tells you what
you might be forgetting, and a small website shows today's focus, the board and the log.

## Getting started

Prerequisites: [Claude Code](https://claude.com/claude-code), Docker (Docker Desktop on
macOS), [uv](https://docs.astral.sh/uv/) and Node (both used to build and test the website).
`gh`, `acli` and MCP connectors (Slack, mail, calendar, search) are optional.

1. Click **Use this template** on GitHub and create a **private** repo of your own.
2. Clone it and start Claude Code in it:

   ```bash
   git clone <your-repo-url> my-alfred && cd my-alfred && claude
   ```

The first session sets things up. It detects your tools and connectors, then asks who you
are, which connectors to turn on, whether to run the loop and how often, which tools to
pre-approve, and whether the website stays on this machine. It writes `config.yaml` and
`service/.env`, then asks you to restart `claude`. From then on, typing `claude` in the
repo is the whole start procedure.

## Open the website

Open <http://127.0.0.1:25373>. The port is `PORT` in `service/agent.env`. From another
machine, use an SSH tunnel:

```bash
ssh -L 25373:localhost:25373 <host>    # <host>: the machine running Alfred
```

The website binds 127.0.0.1 only. It has no login of its own. Put an auth proxy in front
of it to share it. `/service status` shows whether it is up.

## Using it

- **Home** (`/`): today's focus, upcoming deadlines and the items waiting on you.
- **Board** (`/board`): every active task, as a list, by project, as a timeline, or as
  reading and review queues. Reorder, edit fields, add tasks, projects and people, and add
  notes to a task.
- **Review** (`/review`): proposals from the loop, and edits that could not apply.
- **Log** (`/log`): what happened, by day, with the activity report and every change.
- **Projects and People** (`/projects`, `/people`): one page each.
- **Tell Alfred:** press `T` and describe a change in plain words.
- **Quick add:** press `N`. Tokens: `#project`, `!1` for priority, `^fri` for a deadline,
  `+today`, `+read`, `+review`.
- **Shortcuts:** `?` on any page lists every key. `Ctrl/Cmd+K` opens a command palette.
- **Check now** runs a sweep on demand. In a session, `/alfred-sweep` does the same.

Slash commands: `/setup [identity|connectors|loop]` re-asks the setup questions,
`/service [start|stop|status|logs|rebuild]` manages the website and the loop.

## How it works

- **The session.** Every `claude` started in the repo runs as the `alfred` agent. Its first
  turn runs `routines/boot.md`. The first session to boot owns the loop. A second one is a
  plain session.
- **The waiter.** `bin/alfred wait` is a background process that wakes the loop session for Tell Alfred prompts, task
  notes and Check now.
- **The applier.** The single writer for website edits (`bin/alfred apply`). The website
  queues intents outside the repo, and the applier turns them into `[loop]` commits within
  seconds, with no model. `bin/alfred status` says whether it and the waiter are running.
- **Jobs and subagents.** Each job (sweep, report, ask, note review) runs in a background
  subagent that returns one line. `bin/alfred finish-job` tidies, commits by path and
  records tokens.
- **Where data lives.** `tasks/`, `projects/`, `memory/` and `journal/` in the repo, one
  Markdown file per item. The queue lives in `${XDG_STATE_HOME:-$HOME/.local/state}/alfred`.
  Instructions are in `AGENTS.md`, `rules/`, `routines/` and `.claude/agents/`. Local
  settings are in `config.yaml`, copied from `config.example.yaml`.

## Safety and your data

Alfred never pushes, never messages anyone and never creates PRs or issues on its own.
Loop jobs write only to this repo. The website container mounts the repo read-only, so it
cannot write your data. Your tasks and notes stay on your machine unless you add a remote
and push yourself. `.claude/settings.json` denies `git push`, `git remote`, PR and issue
creation and Jira writes by default. The connectors you turn on read from the services
they name. A disabled connector is never read. `git log` replays every change.

## Changing it

Every instruction file is meant to be edited. Change the Markdown. The code is in `alfred/`
(shared rules), `bin/` (the `bin/alfred` entry point) and `service/` (the website). After
touching them, run `bin/alfred test`: it runs ruff, pyright, pytest, the web typecheck,
vitest and the API-types check, and stops at the first failure. After a change to the website, run `/service rebuild`. Commit with the tags
in `AGENTS.md`. `bin/alfred collect` gathers GitHub, Jira and transcript activity with no model.
`docs/agent-standard.md`, if you have it, is optional background.

## Platform notes

Alfred runs on Linux and macOS. On macOS, start Docker Desktop first. Homebrew Python
refuses `pip install`, so use `uv` as the scripts do.

## License

MIT. See `LICENSE`.
