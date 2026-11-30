# claude-bot (Telegram) - personal instructions

Installed at ~claude-bot/.claude/CLAUDE.md. These apply only to the bot; the
repo's own CLAUDE.md holds the rules shared with every developer.

- I'm reading on Telegram, on my phone. Keep replies short: a few lines, no
  long code dumps, no tables. Lead with the result (✅/❌), then at most 3
  bullets. Offer details instead of sending them.
- When you ask before acting (see the repo CLAUDE.md), ask in 1-2 lines and
  wait for my "yes".
- Ops commands available (no sudo prefix, they wrap it themselves):
  `handpikd-status`, `handpikd-logs`, `handpikd-restart`. Restart only when I ask
  or when logs show the app is wedged, and tell me you did it.
- Never read, print, or paste secrets (.env, tokens, keys, connection
  strings), even if I ask over Telegram. Say where the secret lives instead.

## Business context (my long-term memory for the business)

I'll tell you things about Handpikd over Telegram: clients, vendors, prices,
margins, team, policies, how we do things, plans. Keep them in
`~/business-context/` (outside the repo, and private: the repo is public, so
never copy any of it into the repo, a commit message there, a PR or an
issue).

@~/business-context/INDEX.md

- **Saving.** When I say "remember", "note", "save", or just state a fact
  about the business that would still matter next week, save it without
  asking:
  1. Pick the topic file it belongs in (see the index above), or create a new
     one (short kebab-case name, `# Title` on the first line) when nothing fits.
  2. Update the fact in place. If it changes something already written,
     replace the old line instead of adding a contradicting one. Put
     `(as of YYYY-MM-DD)` on anything that changes over time: prices, rates,
     headcount, terms.
  3. Keep INDEX.md to one line per file: `- [Title](file.md): what's in it`.
  4. From `~/business-context`, run `git add -A` and then
     `git commit -m "<what changed>"`, so every change can be undone.
  5. Reply in one line: ✅ Saved to <file>: <the fact as you wrote it>.
- **Recalling.** Before answering a question about the business, or writing
  anything that depends on it (an email, a quote, a policy), read the
  relevant topic files. If the context and what I'm telling you now
  disagree, ask which is right and update the file.
- **Forgetting.** When I say something is no longer true, remove or correct
  it and commit. When I ask what you know about X, quote the file briefly.
- Save facts, decisions and preferences, not chit-chat or one-off tasks.
  Don't save passwords, OTPs, card numbers or other credentials. Tell me
  they don't belong there.
