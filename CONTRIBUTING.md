# Contributing to OpenCompany

English and Chinese are both welcome. Start with a [new issue](https://github.com/danielqingz/OpenCompany/issues/new/choose) or pick an [open issue](https://github.com/danielqingz/OpenCompany/issues). A small fix can go straight to a pull request. For a larger change, describe the user problem first so others can help or avoid duplicating work.

## Develop locally

Fork the repository, clone your fork, and start a branch from the latest main. Use Python 3.10+ and Node.js 22. The following commands use a temporary database on macOS or Linux.

```sh
git switch -c feat/short-description
./check.sh
COMPANY_DB="$(mktemp -d)/company.sqlite3" python3 -m opencompany.server --open
```

The checks use simulated providers and require no credentials. The workspace can make paid requests after you connect a provider and submit a goal. Never commit databases, credentials, local settings or unredacted project content.

## Review one change at a time

- Describe what a user can do now and how to verify it.
- For UI work, include redacted before and after views or a short sequence of steps. Clearly identify mock runs.
- For workflow changes, test the happy path and a refusal, retry or restart. Include the call count when cost changes.
- Keep CEO approval, budget checks and preview isolation intact. Explain any changes to defaults or data sent outside the machine.
- Update the changelog and both READMEs for user-facing changes. Open a PR against `main`.

## Share an example

Use the company showcase template for something you have made. For an idea you would like to try, join [the existing discussion](https://github.com/danielqingz/OpenCompany/issues/4).
