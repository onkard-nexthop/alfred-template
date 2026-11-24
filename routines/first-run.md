# First run on this machine

`routines/boot.md` sends you here when `.claude/alfred-host-initialized` is missing. This
is a fresh machine. Set it up as a short conversation. It is the one time you ask the owner
anything at startup. The `/setup` command re-runs the questions later.

1. **Detect before asking.** Run these and note what works:
   ```bash
   timedatectl show -p Timezone --value 2>/dev/null || cat /etc/timezone
   gh auth status 2>&1 | head -3
   acli jira workitem search --jql 'assignee = currentUser()' --limit 1 >/dev/null 2>&1 && echo acli ok
   docker compose version
   git config user.name; git config user.email
   ls -d ~/.claude/projects
   ```
   Slack, Gmail, Google Calendar and Glean show up as `mcp__…` tools. Their presence in
   your tool list is the detection. Report what you found in three or four lines.
2. **Fix what's missing, with the owner.** `gh auth login` and connector logins are
   interactive. Give the exact command to run (`! gh auth login`, or `/mcp` for a
   connector). For Jira, read AGENTS.md's note on Jira auth before suggesting anything.
3. **Ask the setup questions.** Read `config.yaml` first. Skip any question it already
   answers. While `owner.name` is blank, the config is the template's and its values are
   only defaults, so ask everything. Batch the questions into as few AskUserQuestion calls
   as the tool allows. Collect typed values (handles, URLs, keys) in one follow-up message.

   | Question | Default | Writes | Skipped when config.yaml has |
   |---|---|---|---|
   | Name and timezone | `git config user.name`, the detected zone | `owner.name`, `owner.timezone` | both |
   | Connectors | every detected one on | `connectors.<name>.enabled`; GitHub `login`, `org`, `repos`; Jira `base_url`, `project_keys` | a block for each detected connector, and the values each enabled one needs |
   | The loop | daily at 08:03 | `loop.enabled`, `loop.sweep_cron` | a `loop:` block |
   | A first project | one `general` project | `projects:`, `projects/<slug>.md` | an entry under `projects:` |

   The loop question has four choices:
   - **Daily at 08:03**, the default: `sweep_cron: "3 8 * * *"`.
   - **Weekdays only:** `"3 8 * * 1-5"`.
   - **Every N hours:** `"7 */N * * *"`.
   - **Off:** `enabled: false`. There is no scheduled sweep and no waiter. Website clicks still
     apply, because the apply-loop needs no model. Notes and "Tell Alfred" prompts wait
     for a session with the loop on.

   Edit `config.yaml` one key at a time, and keep its comments. Give each new project a
   `projects/<slug>.md` with `slug`, `name` and `status: active` frontmatter, then
   Objectives, Timeline and Notes headings.
4. **Ask once about permissions.** Batch it with step 3 when there is room. Skip it when
   `.claude/settings.local.json` already allows these tools. Alfred runs unattended, so a
   tool call that waits for approval stalls the loop until the owner comes back. On a yes,
   merge this into `.claude/settings.local.json` and keep anything already there:
   ```json
   { "permissions": { "allow": [
       "Bash", "Read", "Edit", "Write", "Glob", "Grep", "WebFetch", "WebSearch",
       "mcp__claude_ai_Slack", "mcp__claude_ai_Gmail", "mcp__claude_ai_Google_Calendar",
       "mcp__claude_ai_Google_Drive", "mcp__claude_ai_Claude_Docs", "mcp__glean_default"
   ] } }
   ```
   Add the prefix of any other connector in use. A bare `mcp__<server>` allows all of that
   server's tools. Don't use `defaultMode: bypassPermissions`. Claude Code ignores it in
   project and local settings, and the session drops out of auto mode.
5. **The website.** `service/.env` is the one place for the website's settings. Run
   `bin/alfred service start`. It writes the file when it is missing (`ALFRED_UID`,
   `ALFRED_GID`, `ALFRED_TZ` from `owner.timezone`, `ALFRED_STATE_HOST`,
   `ALFRED_PORT`), builds the image, starts the container and the apply-loop, and checks
   `/healthz`. `ALFRED_STATE_HOST` defaults to `${XDG_STATE_HOME:-$HOME/.local/state}/alfred`.

   The site has no login of its own, so it listens on this machine only (`127.0.0.1`). Don't
   ask about the network. Reach it through an auth proxy such as
   the Retinue portal, over an SSH tunnel. `ALFRED_PORT` in `.env` overrides the default
   `25373`.
6. **Blank indexes.** Copy each template whose target is missing, and create its directory
   if needed. The first tidy regenerates the two generated ones.

   | From `setup/templates/` | To |
   |---|---|
   | `tasks-INDEX.md` | `tasks/INDEX.md` (generated) |
   | `reading-INDEX.md` | `tasks/active/reading/INDEX.md` (generated) |
   | `people.md` | `memory/people.md` (generated) |
   | `threads.md` | `memory/threads.md` |
7. **Explain the usage model** when you asked the identity question. Say this in about
   three lines:
   > The tasks, journal and memory live in this repo and stay on this machine. Nothing
   > pushes anywhere. For a backup, the owner adds a private remote.

   Change no git configuration and add no remote. The owner decides where their data goes.
8. **Finish.** Make sure `.gitignore` lists `.claude/settings.local.json` and
   `.claude/alfred-host-initialized`. Write the marker:
   ```
   template_version: 2
   initialized: YYYY-MM-DD
   ```
   Commit the files you created, by path. `config.yaml` is untracked and stays out of git. Tell the owner to exit and run
   `claude` once more, so the permissions take effect. Stop.

## Reconfigure (`/setup`)

`/setup [identity|connectors|loop]` re-asks the questions later. If
`.claude/alfred-host-initialized` is missing, this machine was never set up. Say so in one
line, follow the steps above, and stop. Otherwise:

1. **Detect.** Run step 1's detection, so the connector question reflects what works today.
2. **Ask.** Use step 3's question block, minus the first project, with the current
   `config.yaml` values as the defaults. With an argument, ask only the named questions.
3. **Write `config.yaml` and nothing else.** Change only the keys whose answer changed, one
   key at a time, keeping the comments. Never touch `tasks/`, `journal/`, `memory/` or
   `projects/`. A reset is a separate request that needs a confirmation naming what will be
   deleted. `config.yaml` is untracked, so there is nothing to commit.
4. **Apply a loop change** when `loop.enabled` or `loop.sweep_cron` changed.
   - **Turned on from off:** no session owns the loop yet. Run `routines/boot.md` steps 2
     and 3. Stop there.
   - **Any other change:** the applier reads `config.yaml` on its schedule, so the new
     `loop.sweep_cron` applies on its own. Act only in the session that owns the loop
     (`bin/alfred owner` says `owner`). **Now off:** stop the waiter's background task. Website
     clicks still apply.
   - In any other session, say the change takes effect when the loop session restarts.

Reply with what changed, one line per key.
