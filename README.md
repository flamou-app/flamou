<p align="center"><img src="docs/images/banniere.png" alt="Flamou, the campfire, with four of its agents around it in a night forest" width="100%"></p>

<p align="center">
  <strong>Your team of local AI agents running on your PC: no cloud, no subscription.</strong>
</p>

<p align="center">
  <a href="https://github.com/flamou-app/flamou/actions/workflows/essais.yml"><img src="https://github.com/flamou-app/flamou/actions/workflows/essais.yml/badge.svg?branch=main" alt="Test status"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-AGPL--3.0--only-FFB03A" alt="Licence: AGPL-3.0-only"></a>
  <img src="https://img.shields.io/badge/Linux%20%7C%20Windows-beta-1E2438" alt="Linux and Windows, beta">
</p>

<p align="center"><b>English</b> · <a href="README.fr.md">Français</a></p>

Give Flamou a job the way you would message a colleague. Your agents split the work, check each other, and ask you before they send, pay, publish or delete anything. The AI model, their memory and your files stay on your computer.

![The camp, Flamou's home screen: agents and project tents around the fire](docs/images/01-campement-pc.png)

> [!NOTE]
> **Early beta.** Packages for Windows and Linux are on the [releases page](https://github.com/flamou-app/flamou/releases), or you can [run it from source](#run-it-from-source). The app is available in English and French: you choose on the first screen, and can change it later (Spanish is planned). It is developed on Linux and tested in a Windows 11 virtual machine. Do not trust it with anything irreplaceable.

## What it does

### One tent per project

Each project gets its own *établi* (workbench): a tent with its team, its conversation, its memory and a task board the agents keep up to date themselves. Nothing leaks from one project to another.

![Inside a project tent: the task board and the team around the table](docs/images/02c-tente-etabli-pc.png)

### A team that works, and asks first

| They talk, delegate and review each other | You approve what matters |
|:---:|:---:|
| <img src="docs/images/02a-etabli-pc.png" alt="Three agents answering in a project conversation"> | <img src="docs/images/02b-a-decider-pc.png" alt="Two emails waiting for approval on the À décider screen"> |
| **Routines run on their own** | **Each agent only gets the tools you give it** |
| <img src="docs/images/04-routines-pc.png" alt="Five routines with their agent, schedule and next run"> | <img src="docs/images/05-capacites-pc.png" alt="The Capacités screen, showing which agent can use what"> |

- **Two agents are always there.** *Flamou*, the butler, passes each request to the right agent. *Forgeron*, the blacksmith, creates and tests new ones.
- **14 tool families**, granted agent by agent: files, email, Chrome, sandboxed terminal, git, desktop, Android, MCP services, local 3D and more.
- **Real documents, and correct totals.** Agents read Excel, Word, PowerPoint, LibreOffice and PDF, create Word, Excel and PDF files, transcribe recordings and read scans, on your PC. Totals in tables are recalculated by the program, without AI.
- **A memory you can open.** Five readable layers, kept on your PC with their history. You can correct them and undo a change.
- **Quick bar.** Press Ctrl+Alt+F in any app to ask an agent something and read the answer there. It is on from the start; the first launch tells you, and lets you turn it off.
- **Reminders** ring on the PC and the phone, or hand work to an agent at the time you say.
- **Routines** start on a schedule or on an event: a file, a web page, a webhook, a finished task. They stay quiet when there is nothing to report.

### Your phone keeps you in touch

<p align="center">
  <img src="docs/images/03a-mobile-hub.png" alt="The phone hub with agents, workbenches and pending decisions" width="260">
  &nbsp;&nbsp;
  <img src="docs/images/03b-mobile-direct.png" alt="Direct: an agent fills in a spreadsheet on the PC, seen from the phone" width="260">
</p>

The hub brings your agents, messages and pending decisions to your phone. *Direct* shows the PC screen live, only when you ask, and cuts off when you leave. Remote access goes through your own Tailscale network. The PC still does all the computing.

## Which model for your PC?

On first launch, Flamou measures your PC and suggests a model it can download and check for you. All catalogue models are under Apache 2.0.

| Your PC | Suggested |
|---|---|
| No graphics card, 8 or 16 GB of memory | An online AI with your own API key; Qwen3.5 4B works, slowly |
| No graphics card, 32 GB of memory | Qwen4 35B-A3B, light version, slow to read |
| 6 GB card, 16 GB of memory | Qwen3.5 4B |
| 8 GB card, 16 GB of memory | Qwen3.5 9B |
| 12 GB card, 16 GB of memory | Qwen4 35B-A3B, light version |
| 8 GB card or more, 32 GB of memory | Qwen4 35B-A3B, balanced version |

Gemma 4 12B and Muse Glimmer 1.5 30B are in the catalogue too. Models run on `llama.cpp`; you can also plug in Ollama, LM Studio or an API key. Every combination: [recommended models](docs/MODELES-CONSEILLES.md) (in French).

## Speed

On a PC, the slow part is reading all the context again before the first word. Flamou keeps what the model has already read on disk (6 GB at most) and picks it up again.

| | Before optimisation | Today |
|---|---:|---:|
| Same agent, in another conversation | 39.6 s | **4.2 s** |
| Very first message, cold start | 48.6 s | **24 s** |
| A task handed to a colleague, then reviewed | 294 s | **130 to 166 s** |
| Reading the context | 208 tokens/s | **363 tokens/s** |
| Writing the answer | 14.5 tokens/s | 15.2 tokens/s |

This compares Flamou with itself, on 22 December 2026, on a single PC: 12 GB Radeon RX 6700 XT, 60 GB of memory, high-precision Qwen4 35B-A3B. The team task was run once before and three times after. Your PC will give different figures: measure it with [`bancs/performances.py`](bancs/performances.py). [Conditions and other models](docs/MODELES-CONSEILLES.md#vitesses-mesurées) (in French).

## What stays, what leaves

| Stays on your PC | Uses the Internet, if you turn it on |
|---|---|
| Conversations and agent memory | An online AI: the conversation then goes to that provider |
| Your files | What you connect: mailbox, services, web pages |
| Passwords and tokens, in the system keyring | Downloads of the engine and the models |
| | Phone notifications, encrypted |
| | Checking for updates: one request a day at most to GitHub, with nothing about you |

There is no Flamou server, no account and no telemetry.

## Safety

An email or a web page can hide instructions, and a model may obey them. Flamou assumes it will happen and holds back the action itself:

- once outside content enters a conversation, permissions given in advance no longer count;
- agents' commands run in a sandbox (`bubblewrap` and `seccomp`, through WSL 2 on Windows), or are refused if it is missing;
- purchases can never be approved in advance.

No outside security review has been done yet. [SECURITY.md](SECURITY.md) says what is protected, what is not, and how to report a flaw privately.

## Run it from source

You need Python 3.12 or later. On Debian, Ubuntu or Mint, install what the commands below rely on; `bubblewrap` is the sandbox for agents' commands:

```bash
sudo apt install git python3-venv bubblewrap
```

Then (on Windows, use `.venv\Scripts\` instead of `.venv/bin/`):

```bash
git clone https://github.com/flamou-app/flamou.git
cd flamou
python3 -m venv .venv
.venv/bin/pip install -e .
.venv/bin/guilde serveur
```

The interface opens in your browser and asks three things: your name, your AI and your first agent. `guilde` is Flamou's technical name, used by the Python package and the command.

Official packages are on the [releases page](https://github.com/flamou-app/flamou/releases): `flamou.deb` (Ubuntu 24.04, Debian 13, Mint 22 and later), `Flamou.AppImage` (other 64-bit Linux) and `Flamou-installation.exe` (Windows 10 and 11).

## Known limits

- **Windows:** on-PC AI has never run on a real Windows PC with a graphics card, and Windows 10 is untested. The installer is not signed, so Windows will show a warning.
- **English:** the interface was translated recently. A few rare messages may still appear in French.
- **macOS and ARM:** no package.
- **Android:** the companion app's source code is not in this repository yet.
- **Online services:** the 12 preset MCP services have not all been tested end to end with a real account.
- **Updates:** if you agree, Flamou tells you when a new version is out and installs it in one click. It never installs one on its own. With the `.deb`, your system asks for your password, and an update that does not open will not roll back by itself. This feature is brand new.

## Find your way around

| Folder | What is in it |
|---|---|
| [`guilde/`](guilde) | The engine: agents, teams, memory, tools, local server and web interface |
| [`bureau/`](bureau) | The desktop window (Tauri, Rust) |
| [`extension/`](extension) | The Chrome extension |
| [`construction/`](construction) | Builds the Linux and Windows packages |
| [`tests/`](tests), [`bancs/`](bancs) | Automated tests, including booby-trapped emails and pages, and test benches |
| [`docs/`](docs) | Guides and technical documentation |

The interface has no JavaScript dependency, and its avatars run on a home-made WebGL engine under 48 KB. Start with the [documentation index](docs/README.md) or the [architecture](docs/ARCHITECTURE.md). Most documents are in French; [llms-full.txt](llms-full.txt) is a full reference in English.

## Contributing

Bug reports, ideas and Windows tests help the most right now, in English or French: see [CONTRIBUTING.md](CONTRIBUTING.md).

Flamou was written with the help of an AI, Claude, and its author uses it every day.

## Licence

© 2026 the Flamou authors (« les auteurs de Flamou »). Free software under the GNU Affero General Public License, version 3 only (`AGPL-3.0-only`), with no warranty. See [LICENSE](LICENSE) and [the components it includes](COMPOSANTS.md).

Product names mentioned here belong to their owners. Flamou is not affiliated with them.
