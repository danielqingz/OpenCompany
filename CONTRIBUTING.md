# Contributing to OpenCompany

English and Chinese are both welcome. Start with a [new issue](https://github.com/danielqingz/OpenCompany/issues/new/choose) or pick an [open issue](https://github.com/danielqingz/OpenCompany/issues). A small fix can go straight to a pull request. For a larger change, describe the user problem first so others can help or avoid duplicating work.

## Share a company template

You can contribute a team without writing code. Choose **Export template** in a staffed office, or adapt a gallery team with **Edit template → Preview team → Export template** without an API key. Give the team a public example and one observable acceptance check. Preview all fields, especially role names, then download the JSON. Reopen it via **Company templates → Import a JSON file** to check the handoff. Previewing the team requires no model call.

- To share a result, [open a showcase](https://github.com/danielqingz/OpenCompany/issues/new?template=company_showcase.md) and include the reviewed JSON in a code block.
- To propose a built-in team, add one uniquely named JSON file in [the gallery](opencompany/web/templates/) and its English version under the same name in [en](opencompany/web/templates/en/), link it in both READMEs and run `./check.sh`. Describe a failure the reviewer should catch and label any simulated output.

The `opencompany/v1` format uses exactly the fields in [launch.json](opencompany/web/templates/launch.json). Include a title, an example (empty string allowed), criteria, a delivery type (`document` or `web`) and 2–7 roles. Assign one `author`, one independent `reviewer` and any remaining roles to `support`. Operations and legal join automatically. Support roles work independently before the author assembles the result.

For projects started without a template, export suggests generic duties and leaves the example blank. Write public instructions instead of copying private task details. The file excludes project history, model connections, materials, budget and permissions. Read imported text before using it. Role instructions and criteria can reach the models you choose.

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
- New interface text needs an English entry in [i18n.js](opencompany/web/i18n.js), keyed by the Chinese wording. The checks fail when one is missing.
- For workflow changes, test the happy path and a refusal, retry or restart. Include the call count when cost changes.
- Keep CEO approval, budget checks and preview isolation intact. Explain any changes to defaults or data sent outside the machine.
- Update the changelog and both READMEs for user-facing changes. Open a PR against `main`.

## Credits and forks

Please contribute only material you have permission to share under the [MIT License](LICENSE). For third-party code, artwork or text, include the source and applicable license in your pull request and preserve any required notices.

Forks are welcome. If you publish your own build, please identify who maintains it so users know where to get support. A suggested credit is “Our team maintains this fork independently of [danielqingz/OpenCompany](https://github.com/danielqingz/OpenCompany).” This wording and link are optional.

## Share an example

Use the company showcase template for something you have made. For an idea you would like to try, join [the existing discussion](https://github.com/danielqingz/OpenCompany/issues/4).
