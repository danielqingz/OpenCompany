<h1 align="center">
  <img src="assets/readme/mark.svg" alt="OpenCompany" width="40" valign="middle" /> OpenCompany
</h1>

<p align="center">
  <a href="https://github.com/danielqingz/OpenCompany"><img src="https://img.shields.io/github/stars/danielqingz/OpenCompany?style=flat&amp;label=%E2%98%85&amp;color=08C" alt="GitHub stars" /></a>
  <img src="https://img.shields.io/badge/license-MIT-08C?style=flat" alt="License: MIT" />
  <img src="https://img.shields.io/badge/python-3.10%2B-08C?style=flat" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/macOS%20%7C%20Windows%20%7C%20Linux-4493F8?style=flat-square" alt="macOS, Windows, Linux" />
</p>

<p align="center">
  <sub>English · <a href="README.zh-CN.md">中文</a> · An independent project by <a href="https://github.com/danielqingz/OpenCompany">Jiaqing Zhang (@danielqingz)</a></sub>
</p>

<h2 align="center">Your own AI company. You're the CEO.</h2>

<p align="center">
  Open source, running on your own computer. Bring your own models, give the team a goal and a budget. They split the work, draft, and review each other. When they need a decision, they knock.
</p>

<h3 align="center"><a href="#install"><ins>Get started</ins></a> &nbsp;·&nbsp; <a href="CHANGELOG.md"><ins>Changelog →</ins></a></h3>

<p align="center">
  <img src="assets/readme/night-office.svg" alt="A pixel office with five agents at their desks. Two have speech bubbles and are waiting for the CEO." width="960" />
</p>

## Company templates

Pick **Company templates** on the start screen. Try the example or type your own goal. Each team comes with a division of labor and a checklist for the reviewer.

| Try this team | Example assignment | What the reviewer checks |
| --- | --- | --- |
| [Product launch · 5 people](opencompany/web/templates/en/launch.json) | Recruit five early testers with an English X post and a Chinese DM | Unsupported promises and unclear invitations |
| [Paper review · 6 people](opencompany/web/templates/en/research.json) | Challenge an abstract and rewrite its conclusion | Changed numbers, invented references and overclaiming |
| [App studio · 5 people](opencompany/web/templates/en/studio.json) | Build an offline scoreboard with undo and reset | Empty states, repeated taps and mobile controls |

**Share your team.** Choose **Export template** in the office or template preview, review the public fields and download a JSON file. A friend can open **Company templates → Import a JSON file**, adapt the roles and use their own models and budget. [How to share or contribute a team](CONTRIBUTING.md#share-a-company-template).

## Features

<table>
<tr>
<td width="50%" valign="top">

### Pixel Office

Every agent has a desk. When one needs you, a bubble appears. Open it, read the proposal, make the call. Everyone else keeps working while you think.

</td>
<td width="50%" valign="top">

### You Set the Goal

Write a goal and a budget. The lead proposes roles, tasks, and a model for each agent. Approve it to start, or send it back.

</td>
</tr>
<tr>
<td width="50%" valign="top">

### Bring Your Own Models

Connect up to eight models. Switch the developer or reviewer to another model before kickoff and see the cost estimate update.

</td>
<td width="50%" valign="top">

### Keep the Team for Version Two

After sign-off, choose **Continue from this version** and ask for a win streak counter. The developer gets the accepted source. The reviewer checks the update. Compare both versions and try the app before signing off.

</td>
</tr>
<tr>
<td width="50%" valign="top">

### Take Over a Project

Paste notes, drop a folder or a zip, or give a public GitHub URL. The team reads it first and writes a one-page brief for you to correct.

</td>
<td width="50%" valign="top">

### Finance, HR, Legal

They handle the routine themselves: estimating pay, approving hires, checking privacy and policy. Only the exceptions reach you.

</td>
</tr>
<tr>
<td width="50%" valign="top">

### Review and Rework

Every deliverable gets a reviewer. If rework doesn't settle it, the draft comes to you with the reviewer's objections attached.

</td>
<td width="50%" valign="top">

### Web and Sandbox

Switch it on and agents can search the web and run code in the model provider's sandbox to check their work. Off by default.

</td>
</tr>
<tr>
<td width="50%" valign="top">

### Apps You Can Try

For a build goal the team delivers HTML, CSS, and JavaScript source. Play it in an isolated preview before you sign off, send it back with the code attached, or download the ZIP.

</td>
<td width="50%" valign="top">

### Right-Sized Effort

A one-line slogan is not treated like a big project. Team size and effort are automatic by default, or pick Instant, Medium, or High yourself.

</td>
</tr>
</table>

<p align="center">
  <img src="assets/readme/launch.png" alt="New company: write a goal or pick a template, choose a model, generate the plan" width="49%" />
  <img src="assets/readme/rules.png" alt="Company rules: one charter and five editable procedures" width="49%" />
</p>

**Also in the box:**

- **Company rules**: one charter and five procedures, all plain text, editable under **Advanced**.
- **Model limits**: set max total tokens and max output per task under **Advanced**, including unlimited; truncated replies retry with a larger budget.
- **Pay ledger** shows each version’s estimated cost. Expand it for preparation, drafting, review and legal. Unconfirmed charges stay separate until you check the bill and release them.
- **Change things mid-run**: add an agent, switch a model, add material. No restart.
- **Retry a review** without regenerating the draft. Rate limits and overloaded platforms are retried automatically, up to twice. A timeout with unknown charges waits for your decision.
- **History** keeps each milestone, including Markdown drafts and versioned web projects. Delete the records you no longer need.
- **English and Chinese**: the page follows your browser's language. Switch any time in the top bar. New projects are planned and written in the language you start them in, unless your goal says otherwise.
- **No dependencies**: Python standard library only. Data lives in a local SQLite file.

---

## Supported Models

<p>
  <kbd>OpenAI</kbd> &nbsp;
  <kbd>Anthropic</kbd> &nbsp;
  <kbd>Google Gemini</kbd> &nbsp;
  <kbd>DeepSeek</kbd> &nbsp;
  <kbd>xAI Grok</kbd> &nbsp;
  <kbd>Mistral</kbd> &nbsp;
  <kbd>Qwen</kbd> &nbsp;
  <kbd>Z.ai</kbd> &nbsp;
  <kbd>Groq</kbd> &nbsp;
  <kbd>OpenRouter</kbd> &nbsp;
  <kbd>Ollama</kbd> &nbsp;
  <kbd>+ any OpenAI-compatible endpoint</kbd>
</p>

Choose from GPT-5.4 mini, 5.4, 5.5, 6 Luna, 6.1 Terra, 6.2 Sol and 6.3 Astra, or Claude Haiku 5.5, Sonnet 5.6, Opus 5.5, Opus 5.6 and Fable 5.2, subject to API account access. For anything newer, choose **Another model…** and enter its ID and prices. The first row plans the work. Additional models on the same provider and endpoint can reuse its key.

Default models and prices are listed in the [runtime guide](docs/RUNTIME.md) (Chinese).

---

## Install

**Desktop preview**　[Build for macOS or Windows](docs/DESKTOP.md). The desktop bundle includes Python and stores projects in your user data folder. Signed installers are not yet available.

You need Python 3.10+ and an API key from a model provider. A local Ollama model needs no key.

### Install the command

With [uv](https://docs.astral.sh/uv/) or [pipx](https://pipx.pypa.io/):

```sh
uvx --from git+https://github.com/danielqingz/OpenCompany opencompany --open
pipx install git+https://github.com/danielqingz/OpenCompany   # then: opencompany --open
```

An installed copy keeps its projects in your user data folder, shared with the desktop app. Run one of them at a time.

### Run from source

```sh
git clone https://github.com/danielqingz/OpenCompany.git
cd OpenCompany
python3 -m opencompany --open
```

- **Windows**: use `py -3 -m opencompany --open` for the last line
- **macOS**: or double-click [OpenCompany.command](OpenCompany.command)
- If the browser doesn't open, go to [127.0.0.1:8741](http://127.0.0.1:8741/). Press Ctrl+C to stop.
- **Port in use**: add `--port 8742`. A second copy also needs its own database, set with `COMPANY_DB=/path/to/other.sqlite3`.
- **Keys from the environment**: if `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` or another provider's usual variable is set when the server starts, you can leave the key field empty.

### Try the app before signing off

Choose **Build an app** or ask for an offline rock-paper-scissors app with a scoreboard. To override automatic routing, use **Company and team settings** → **Deliverable**. Review the delivery format at team approval.

Open a desk bubble or **Needs your decision** to review pending requests. Check the affected roles and any extra reservation. The next pending request opens after you decide.

Select text and click **Quote selection** to quote a passage. In a running preview, click **Annotate element** and pick a control. Add your instructions and choose **Send back** to send the version and reference back to its author.

After a revision, compare the opening lines and lengths and see what changed for each request. Ask for “only change the first sentence” and the rest is checked character by character. You decide whether the new hook works.

Click **Run app**, play a round, then approve or request changes. **Download project ZIP** exports the HTML, CSS and JavaScript. Inspect generated code before running it outside the preview sandbox. Unzip and open index.html to run locally.

[Rock-paper-scissors example](examples/rock-paper-scissors/)

### First run

Connect one model. Leave team size and effort on **Auto** and keep web and sandbox off.

| Field | Example |
| --- | --- |
| Company name | Night Shelf |
| Long-term goal | Help our neighborhood book club welcome first-time readers. |
| First milestone | Write a 100-word invitation and a 60-minute agenda. |

Enter a goal or pick a template, then select a model. If Ollama is detected, you can switch to a local model. Find the optional company name and first milestone under **Company and team settings**.

Click **Plan the team** to review the team and estimated remaining pay, then **Approve and start**. Answer requests at the desks and sign off at the end.

The example above calls for two deliverables. Try “Write a tagline for our book club” instead. For simple copy, the lead assigns a writer and an independent checker. Legal stays on standby. Send the plan back before kickoff if you want research or a fuller review.

---

## Status

Alpha.

- A real model has produced a team plan and completed some tasks. A full project through sign-off, app delivery, the other providers, and web and sandbox have not been verified with real calls.
- Delivers documents and front-end web apps. No backend code is run and no native apps are packaged. Approving a post or a purchase records the decision. Nothing is published or paid.
- No PDF or private repository import.

What's next is in the [TODO](TODO.md) (Chinese).

---

## Cost and Privacy

- **The budget is not a billing cap.** Pay is estimated from configured prices. Your provider's bill is what counts. With web and sandbox on, a task can exceed what was reserved for it.
- **Local use only.** The server listens on your machine and has no login. Don't expose it to the internet.
- **Keys stay in memory.** API keys are never written to disk and are gone after a restart, unless you supply them through environment variables.
- **Material goes to your model provider.** Projects, source material, and decisions are stored locally in plain text. Remove anything sensitive before you upload.

---

## Developing

[Report a problem, suggest a workflow improvement or share your company](https://github.com/danielqingz/OpenCompany/issues/new/choose). Small pull requests are welcome. See the [contributing guide](CONTRIBUTING.md).

```sh
./check.sh
```

Needs Python and Node.js 22. Tests use stand-in models and never call a provider.

[Runtime guide](docs/RUNTIME.md) · [Changelog](CHANGELOG.md) · [Roadmap](TODO.md)

## About this project

Jiaqing Zhang started [danielqingz/OpenCompany](https://github.com/danielqingz/OpenCompany) in [December 2026](https://github.com/danielqingz/OpenCompany/commit/0b56dfacabecd47916291570eb49690b1d83cba8) as a personal experiment in running an AI team from a pixel office. This project is independent of other products and organizations named OpenCompany. We list model providers to describe compatibility. Inclusion does not imply a partnership or endorsement.

If you share a demo or write about the project, we’d appreciate a link to [danielqingz/OpenCompany](https://github.com/danielqingz/OpenCompany) so readers can find this project.

## License

OpenCompany is free and open source under the [MIT License](LICENSE). Keep the copyright and permission notices in all copies or substantial portions of the software. Linking back is optional.
