# Agent skills

A collection of skills for AI coding agents, in the open [Agent Skills](https://agentskills.io) format (`SKILL.md`).
Made with Claude Code; other agents that support the format, such as OpenAI Codex, can load them too. Each skill has
its own folder, and its README says what works where.

| Skill | What it does | Needs |
|---|---|---|
| [trips](plugins/trips/README.md) | Builds a private itinerary, costs and change log from your travel booking emails | Gmail, macOS |
| [tax-refund-docs](tax-refund-docs/README.md) | Gathers tax-refund documents from Gmail and Drive into yearly folders with a summary Excel. Israel included, other countries by a small rules file | `gmail-api`, `google-api`, Gmail, Drive, macOS |
| [gmail-api](gmail-api/SKILL.md) | Searches Gmail and downloads attachments in bulk; used by tax-refund-docs | `google-api`, Gmail |

[google-api](google-api/README.md) is not a skill. It is the Google sign-in code that skills share.

## Install
**trips as a Claude Code plugin:** run `/plugin install trips --marketplace zvikaga/claude-skills-public`, then
`/trips:trips demo` to try it. Install it either this way or by copying, not both.

**Any skill, by copying:**
1. Download this repository (green **Code** button → Download ZIP, or `git clone`) and open a terminal in its folder.
2. Copy the skill you want into your agent's skills folder, together with any folders listed under "Needs".
   For trips in **Claude Code**:

   ```bash
   mkdir -p ~/.claude/skills && cp -Rn plugins/trips/skills/trips ~/.claude/skills/
   ```

   For trips in **OpenAI Codex**:

   ```bash
   mkdir -p ~/.agents/skills && cp -Rn plugins/trips/skills/trips ~/.agents/skills/
   ```

   For tax-refund-docs, use `tax-refund-docs gmail-api google-api` instead of `plugins/trips/skills/trips` in the same command.

   For another agent, use the skills folder named in its documentation. This doesn't overwrite files you already have there.
3. Follow the setup steps in the skill's own README, then start a new session.

## Changing trips
`plugins/trips` is a complete plugin and the only copy. Raise `version` in `plugins/trips/.claude-plugin/plugin.json` for
every release. Run `git config core.hooksPath .githooks` once per clone, to stop commits that add a real email address.

## Releasing skills-gauth
`google-api` also builds the Python package `skills-gauth`, so that a skill can install the sign-in code instead of
needing the folder next to it. trips uses the package; the other skills still use the folder.

To release: raise `version` in `google-api/pyproject.toml` in a PR. After the merge, push a tag with that version, for
example `git tag skills-gauth-v0.1.1 origin/main && git push origin skills-gauth-v0.1.1`. A released version can't be
replaced, only followed by a new one.

## Reporting a problem
Don't paste real emails, confirmation codes, `credentials.json`, token files or your data folders into an issue.
Replace personal details with made-up ones first.

## License
MIT, see [LICENSE](LICENSE). A personal project, not affiliated with Anthropic, OpenAI, Google or any other company named here.
