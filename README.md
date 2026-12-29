# Skills for Claude Code

A collection of skills for [Claude Code](https://claude.com/claude-code). Each skill has its own folder.

| Skill | What it does | Needs |
|---|---|---|
| [trips](trips/README.md) | Builds a private itinerary, costs and change log from your travel booking emails | `google-api`, Gmail, macOS |

[google-api](google-api/README.md) is not a skill. It is the Google sign-in code that skills share.

## Install
1. Download this repository (green **Code** button → Download ZIP, or `git clone`) and open a terminal in its folder.
2. Copy the skill you want into `~/.claude/skills/`, together with the shared folders listed under "Needs". For trips:

   ```bash
   mkdir -p ~/.claude/skills && cp -Rn trips google-api ~/.claude/skills/
   ```

   This doesn't overwrite files you already have there.
3. Follow the setup steps in the skill's own README, then start a new Claude Code session.

## Reporting a problem
Don't paste real emails, confirmation codes, `credentials.json`, token files or your data folders into an issue.
Replace personal details with made-up ones first.

## License
MIT, see [LICENSE](LICENSE). A personal project, not affiliated with Anthropic, Google or any other company named here.
