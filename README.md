# Alfred

A personal planning and note-taking system that runs as Claude Code in a git repo.

Tasks, project pages, notes on people and a daily activity report. All of it is plain
Markdown, on your machine, and hand-editable. Claude keeps it in sync, sweeps whatever
external systems you connect, and makes sure you are not forgetting anything. A small
website gives you today's focus, the board, the log and a box to tell Alfred what
changed.

## Getting started

This repo is a GitHub template.

1. Click **Use this template** on GitHub, and create a **private** repo of your own. You
   get one fresh commit and no link back to this template.
2. Clone your new repo and start Claude Code in it:

   ```bash
   git clone <your-repo-url> my-alfred && cd my-alfred && claude
   ```

The first session sets things up. It detects your tools and connectors, then asks who
you are, which connectors to turn on, whether to run the loop and how often, which
tools to pre-approve, and whether the website stays on this machine. It
writes `config.yaml` and `service/.env`, and creates a first project.
Then it asks you to restart `claude`. From then on, typing `claude` in the repo is the
whole start procedure.

To reach the website, open <http://127.0.0.1:25373> (the port in `service/.env`). From another
machine, use an SSH tunnel. `/service status` shows whether it is up.

Want the template's history? `git clone` this repo directly. Then point `origin` at a
private remote of your own before you push anything.

## How it works

Everything Alfred does is described in Markdown that you can read and edit.

| File | What it defines |
|---|---|
| `AGENTS.md` (`CLAUDE.md` symlinks to it) | The operating rules, the task schema, the repo layout |
| `rules/` | Reply style, task management and priority, issue and PR tracking |
| `routines/` | Boot, first run, the loop, the sweep, note review, "Tell Alfred", recurring reminders, the daily activity report |
| `connectors/` | One file per optional integration |
| `config.yaml` | Who you are, what's enabled, the loop schedule, your projects and recurring items |

The pieces:

- **The `alfred` agent.** Every `claude` started here runs as it. Its first turn runs
  `routines/boot.md`.
- **The boot hook** (`bin/alfred_boot.sh`). It starts the website container and the
  apply-loop in the background.
- **The applier** (`bin/alfred_apply.py`). It is the single writer for website edits.
  The website queues *intents* outside the repo. The apply-loop turns them into
  commits within seconds, with no model.
- **The loop session.** The first `claude` to boot owns the loop. It schedules the sweep
  and wakes for website prompts and notes.
- **`bin/collectors.py` and `bin/track.py`.** They read GitHub, Jira and your Claude
  transcripts in plain Python. The sweep acts on what they find: merged PRs close
  tasks, and untracked PRs and issues get one.

If you want Alfred to behave differently, edit the Markdown.

## The loop

The loop is one long-running Claude Code session. Keep it open, in tmux for example. A
second `claude` in the repo sees the loop is taken and is a plain session.

- **On** (`loop.enabled: true`, the default): Claude Code's `CronCreate` runs
  `/alfred-sweep` on `loop.sweep_cron`. A background waiter wakes the session for "Tell
  Alfred" prompts, task notes and "Check now". Jobs run between your turns.
- **Frequency:** daily at 08:03 by default (`"3 8 * * *"`). Weekdays only is
  `"3 8 * * 1-5"`. Every N hours is `"7 */N * * *"`. Claude Code drops a recurring job
  after 7 days, and each sweep re-arms it. Any schedule that fires at least weekly stays
  alive.
- **Off** (`loop.enabled: false`): no cron job and no waiter. Website clicks still apply,
  because the apply-loop needs no model. Notes and prompts wait until a session with the
  loop on.

A loop job writes only to this repo. It never messages you. The website is where you see
what changed. Anything a job inferred without verifying waits for you on `/review`.

`/setup loop` changes the switch or the schedule.

## The website

`http://127.0.0.1:25373` by default. It runs in Docker. The repo is mounted read-only,
so the website can never write your data. Your edits go to a queue, and the applier
commits them.

- **Home** (`/`): Today (overdue, make progress today, up next) beside Upcoming
  (deadlines in the next 14 days), and the items waiting on you.
- **Board** (`/board`): every active task. Views: List, Projects, Timeline, Reading and
  Reviews. Filters live in the URL.
- **Editable:** reorder the board, edit fields, add tasks, projects and people, add notes
  to a task. Every note is reviewed by the model, which applies what you stated outright.
  Quick add (`n`) takes tokens: `#project`, `!1` for priority, `^fri` for a deadline,
  `+today`, `+read` and `+review`.
- **Tell Alfred:** a box behind the "+" menu, and `t`, for changes in plain words.
- **Review** (`/review`): the loop's proposals, and edits that could not apply.
- **Log** (`/log`): what happened, by day: the activity report and every recorded change.
  Commits are a tab of it (`/history`).
- **Projects and People** (`/projects`, `/people`): one page each.
- **Keyboard:** `⌘K` opens a command palette. `?` shows every shortcut.
- **No login.** The site has no auth of its own. Run it behind a reverse proxy that does
  auth, such as the Retinue portal.
- **Bound to `127.0.0.1`.** Anyone who can reach the port can read and edit everything.

The queue lives at `${XDG_STATE_HOME:-$HOME/.local/state}/alfred`, so the repo can sit
anywhere. Set `ALFRED_STATE_HOST` in `service/.env` to use another directory. See `service/README.md`.

## Connectors are all optional

Alfred works with none of them. It still keeps tasks, projects and memory.

| Connector | Needs | Gives you |
|---|---|---|
| Claude transcripts | Claude Code | The sweep's view of your sessions, and the activity report. On by default |
| GitHub | `gh`, authenticated | PR sweeps, review requests, merged-PR closing, activity feed |
| Jira | `acli`, authenticated | Issue sweeps, staleness checks, Done-ticket closing |
| Slack | a Slack MCP server | Message sweep |
| Calendar | a calendar MCP, or enterprise search | 7-day meeting lookahead, meeting-prep closing |
| Email | a mail MCP, or enterprise search | Mail sweep for the daily report |
| Enterprise search | e.g. Glean | Background on docs, tickets and people |

First run detects what you have and asks. `/setup connectors` changes it later. A
disabled connector is never read, and records no failure.

## Commands

| Command | What |
|---|---|
| `what are my tasks` | Overview: `/review` items, today's focus, the ranked list, project groups, overdue callouts, upcoming meetings and a reading item |
| `/setup [identity\|connectors\|loop]` | Re-ask the setup questions and update `config.yaml` |
| `/service [start\|stop\|status\|logs\|rebuild]` | Manage the website, the apply-loop and the loop |
| `/alfred-sweep` | Run the full sweep now |

## Host prerequisites

- **Claude Code.**
- **Python 3 with PyYAML** (`pip install pyyaml`). It is the only third-party import in
  `bin/`.
- **Docker** with Compose, for the website. Alfred works without it, minus the website.
- **Optional:** `gh`, `acli` and MCP connectors (Slack, Gmail, Google Calendar, Glean),
  for the connectors you turn on.

## Layout

```
tasks/active/          open tasks, one Markdown file each
tasks/active/reading/  reading list, with its own index
tasks/active/reviews/  PRs and docs waiting on you, with their own index
tasks/INDEX.md         generated cache for cheap reads
tasks/done/YYYY/MM/    completed, foldered by month
tasks/archived/        dormant and cancelled
journal/reports/       daily activity reports
journal/activity/      raw activity data behind each report
journal/events/        every change, one JSON line each
projects/<slug>.md     objectives, timeline, links
memory/people/         one file per person
memory/threads.md      durable notes across projects
bin/                   the applier, queue, collectors, tracker, waiter and tests
service/               the website
examples/              annotated examples of every file format
```

`examples/` shows the shape of each file. Read those before hand-writing one.

## Your data stays yours

Your tasks, reports and notes live in this repo and stay on this machine. Nothing pushes
anywhere. Alfred commits as it goes, so `git log` replays the whole life of any task.
`bin/backup_mirror.py` keeps a local mirror. For an off-machine backup, add a private
remote and push yourself.

`.claude/settings.json` denies `git push`, `git remote`, PR and issue creation, PR
comments, and Jira create and edit to Claude. It is a default. Remove entries if you want
Claude to do those things. Even then, `AGENTS.md` rule 6 makes Claude ask first.

## Making it yours

Every instruction file is meant to be edited. Alfred is a set of conventions that worked
for one person. Yours will differ. Change the rules, add routines, restructure the repo.
`AGENTS.md` rule 3 tells Claude it owns the shape of this repo, and carries all content
across a restructure.

## License

MIT. See `LICENSE`.
