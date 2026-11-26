# Third-party components

- Active move/capture audio: unmodified Lichess **standard** `Move.mp3` and `Capture.mp3`, source revision 4ee0c580f9317aa7f97e0a1e5f0c5f12f71b9af6, in trainer/static/vendor/lichess-sounds/standard. Source: https://github.com/lichess-org/lila/tree/4ee0c580f9317aa7f97e0a1e5f0c5f12f71b9af6/public/sound/standard . Upstream lists this theme among non-free exceptions without an explicit redistribution license; it is not covered by the SFX AGPL license. See the included standard/README.md and UPSTREAM-COPYING.md.

- Lichess SFX `Move.mp3` and `Capture.mp3` — AGPL-3.0-or-later, Enigmahack and Lichess contributors. Unmodified audio, license and upstream notices included in trainer/static/vendor/lichess-sounds. Source: https://github.com/lichess-org/lila/tree/f4d2e47b97d2d8b5432941bf781ce82d9137a208/public/sound/sfx . License listing: https://github.com/lichess-org/lila/blob/master/COPYING.md .

- python-chess / chess 1.11.2 — GPL-3.0-or-later, Niklas Fiekas and contributors. https://github.com/niklasf/python-chess. Installed via requirements.lock.txt.
- Django — BSD-3-Clause, Django Software Foundation and contributors. https://github.com/django/django.
- Py-FSRS — MIT. https://github.com/open-spaced-repetition/py-fsrs.
- cm-chessboard 8.15.4 — MIT, Copyright Stefan Haack. Unmodified source and LICENSE included in trainer/static/vendor/cm-chessboard.
- Standard Wikimedia chess SVG pieces, as distributed by cm-chessboard — CC BY-SA 3.0; original attribution and source references preserved in assets/pieces/standard.svg and the vendor README. https://creativecommons.org/licenses/by-sa/3.0/ . No changes to the sprite.
- WhiteNoise — MIT; Gunicorn — MIT; Psycopg — LGPL-3.0; refer to installed package notices.

The original application code is GPL-3.0-or-later. Third-party files retain their own terms.

- Stockfish.js 19.0.1 / Stockfish 19, full single-thread NNUE WebAssembly build — GPL-3.0. Unmodified loader, WASM, upstream README and Copying.txt included in trainer/static/vendor/stockfish. Corresponding source and build instructions for this exact release: https://github.com/nmrugg/stockfish.js/tree/v19.0.1 (source archive: https://github.com/nmrugg/stockfish.js/archive/refs/tags/v19.0.1.tar.gz). Distributed npm release: https://www.npmjs.com/package/stockfish/v/19.0.1.
- chess.js 1.4.0 — BSD-2-Clause, Jeff Hlywa and contributors. Unmodified ES module and LICENSE included in trainer/static/vendor/chess-js. Source: https://github.com/jhlywa/chess.js/tree/v1.4.0.
