# Hygiene: keep the project clean and the instructions short

Read when you create files, write instructions, or run shell commands.

- **Scratch output** goes in `.axonloop/runtime/scratch/`. This covers one-off reviews, punch lists, probe scripts and screenshots. Git ignores it and maintenance expires it. Never commit scratch notes.
- **Root stays clean.** Don't create new root files or folders without the owner's approval. `axonloop.py doctor` reports zero-byte files, folders with mangled paths (`C:Usersme`) and stray logs.
- **Shell quoting:**
  - Quote any text that contains `>` or `->`, or the shell creates a file with that name.
  - Use forward slashes or quotes for Windows paths in bash.
  - The Claude Code Bash guard asks before running commands that look wrong.
- **Instructions describe the present.** When a rule changes, rewrite it in place and log the change with `axonloop.py project decision`. Never stack dated "owner rule" paragraphs. `axonloop.py doctor` warns when an instruction file is too large or contains dated rules.
- **Portability:** no drive letters, user names or key paths in tracked settings or instructions.
- **Commits** are task-scoped. `axonloop.py quality commit` warns above `git.max_commit_files`.
- **Hooks** must be cheap (under 2 s) and never run heavy scripts on every tool call. Guards should warn or ask; they should not silently allow when they fail.
- Run `python .axonloop/axonloop.py doctor` after changing settings, agents, skills or instructions.
