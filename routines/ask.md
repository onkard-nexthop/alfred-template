# Ask

The waiter's line is `{"kind":"ask","job":N,"text":"<prompt>","routine":"routines/ask.md"}`.
The owner's text came from the "Tell Alfred" box on the website.

## Run it

- Start line: `Ask (job N)`. `description`: `ask N`.
- Launch one `alfred-asker`. Prompt: `Ask job N: <the line's text>.`

## When it ends

- A finished ask needs nothing more. The asker has already run `bin/alfred finish-ask N`, so the
  reply shows on the website. Say nothing.
- A result that says the ask was not finished: leave it. `finish-job` puts it back in the
  queue, so the next wake retries it.
- A result ending `; needs sweep`: run `bin/alfred sweep-now` after `finish-job`.
- Finish with `finish-job` as `routines/loop.md` says. Use
  `--message "[loop] ask: <the result's summary>"`.
