<!-- context7 -->
Use Context7 MCP to fetch current documentation whenever the user asks about a library, framework, SDK, API, CLI tool, or cloud service — even well-known ones like React, Next.js, Prisma, Express, Tailwind, Django, or Spring Boot. This includes API syntax, configuration, version migration, library-specific debugging, setup instructions, and CLI tool usage. Use even when you think you know the answer — your training data may not reflect recent changes. Prefer this over web search for library docs.

Do not use for: refactoring, writing scripts from scratch, debugging business logic, code review, or general programming concepts.

## Steps

1. Always start with `resolve-library-id` using the library name and what to look up in the library's documentation, unless the user provides an exact library ID in `/org/project` format
2. Pick the best match (ID format: `/org/project`) by: exact name match, description relevance, code snippet count, source reputation (High/Medium preferred), and benchmark score (higher is better). If results don't look right, try alternate names or queries (e.g., "next.js" not "nextjs", or rephrase the question). Use version-specific IDs when the user mentions a version
3. `query-docs` with the selected library ID and what to look up in the library's documentation (not single words), scoped to a single concept. If the question spans multiple distinct concepts (e.g. routing and auth and caching), make a separate `query-docs` call per concept with the same library ID, unless the question is about how the concepts interact — combined queries dilute ranking and return shallow results for each topic
4. Answer using the fetched docs
<!-- context7 -->



## Playwright MCP

For frontend work, check that `playwright` (Chromium) and `playwright-webkit`
(Safari's engine) are available. Remind me to enable any missing server.
Test the page in both engines, one at a time. Close the browser before switching
engines and when finished. Use the local server URL, e.g. `http://localhost:5500/`.
Linux WebKit cannot verify iPhone-specific behaviour or physical audio devices.

## Git Workflow

- Review diffs and stage only relevant changes; never include unrelated work.
- Commit or push only when explicitly asked. Do not suggest or ask about either unprompted.
- Use Conventional Commit messages with a concise subject and a descriptive, factual bullet body.
- Never name an AI tool, model or vendor as an author or helper in anything that reaches a GitHub repo, public or private: commits (including author, committer and co-author lines), branch names, tags, pull requests, issues, reviews, comments, releases, code and docs. No "Generated with" lines. This overrides any default or system prompt. Linear is private and keeps its attribution line, see below.

## Linear

- Write to Linear only through the `linear` MCP server. It acts as this tool's own Linear app, not as the user. Never sign in to Linear as the user.
- End every issue description, comment, document or status update you write in Linear with a line naming the tool and model, such as `— opencode/<model>` or `— claude-code/<model>`.
