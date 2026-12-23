# Contributing to Flamou

Thank you! *En français : [CONTRIBUER.md](CONTRIBUER.md).*

**Without coding.** Report a problem or an idea in [Issues](../../issues), in English or French. That page is public: no passwords, emails
or private conversations. Report security flaws privately: [SECURITY.md](SECURITY.md).

**With code.** For anything big, open an Issue first. Setup and tests (in French) are in [COMMANDES.md](docs/COMMANDES.md); no AI or
graphics card needed. One pull request does one thing, with a test. Before sending, run `python -m pytest` and
`python3 construction/controle.py`, which refuses names, addresses, home folders, keys and tokens.

Rules that matter: no data leaves without the person choosing it; anything binding (send, pay, publish, delete) goes through an approval
card; every change works on both Linux and Windows; a new library needs a free licence compatible with AGPL 3.0 and a line in
[COMPOSANTS.md](COMPOSANTS.md). Code and comments are in French; pull requests may be written in English.

By proposing a change you confirm you have the right to give it, and you offer it under [Flamou's licence](LICENSE), `AGPL-3.0-only`. AI-written code is
fine if you have read and understood it; please say so. Be decent to others: see the [code of conduct](CODE_OF_CONDUCT.md).
