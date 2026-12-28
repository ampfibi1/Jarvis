# Third-party notices

JARVIS is MIT licensed (see [LICENSE](LICENSE)). It contains work from these projects.

| Project | What JARVIS uses | Licence |
| --- | --- | --- |
| [Opensky](https://github.com/saadkamal/opensky) | The phrases in 67 languages for instant commands (`orchestration/phrases.json`), and the ideas of the layered voice wave, of saved workflows (routines) and of looking closer at a part of the screen | MIT, Copyright (c) 2026 Saad Kamal and Opensky contributors |
| [Freefall](https://github.com/walidboulanouar/freefall) | The idea and the English shortcuts of instant commands that need no AI, and the idea of offering the PC to other AI programs (MCP) | MIT, Copyright (c) 2026 Freefall contributors |
| [Atoll, dynamic-island-windows](https://github.com/Fuwni/dynamic-island-windows) | The idea and the spring movement of a small bar that grows when needed | MIT, Copyright (c) 2026 mykolaichechelnytskyi |
| [browser-use](https://github.com/browser-use/browser-use) | The ideas of notes the AI keeps between steps and of noticing that it goes in circles; no code | MIT, Copyright (c) 2024 Gregor Zunic |
| [Windows-MCP](https://github.com/CursorTouch/Windows-MCP) | The idea of reading a whole window as text; no code | MIT, Copyright (c) 2025 Jeomon George |
| [Noise Protocol Framework](https://noiseprotocol.org) | The design of the encrypted connection; the test vector is from [cacophony](https://github.com/centromere/cacophony) | Specification in the public domain; cacophony is in the public domain (Unlicense) |
| [noble cryptography](https://paulmillr.com/noble/) | The encryption in the app (`@noble/curves`, `@noble/ciphers`, `@noble/hashes`), built into it | MIT, Copyright (c) 2022 Paul Miller |
| [barcode-detector](https://github.com/Sec-ant/barcode-detector) and [zxing-wasm](https://github.com/Sec-ant/zxing-wasm) | Reading the pairing code in browsers that cannot do it themselves; built into the browser app | MIT, Copyright (c) 2023 Ze-Zheng Wu; contains [zxing-cpp](https://github.com/zxing-cpp/zxing-cpp), Apache License 2.0 |
| [Lucide](https://lucide.dev) | The line icons in the app (`apps/mobile/src/ui/Icon.tsx`) | ISC, Copyright (c) Lucide Contributors; some icons MIT, Copyright (c) 2013-present Cole Bemis (Feather) |
| [Geist](https://github.com/vercel/geist-font) | The typeface of the app and of the window (Geist and Geist Mono) | SIL Open Font License 1.1, Copyright 2024 The Geist Project Authors; full text in `apps/desktop/src/jarvis_desktop/assets/Geist-LICENSE.txt` |
| [python-xlib](https://github.com/python-xlib/python-xlib) | Mouse, keyboard and windows on Linux; unchanged, in the setup files for Linux | LGPL 2.1 or later, Copyright (C) 2000-2002 Peter Liljenberg and others. The source of JARVIS and `packaging/` let you build it with another version |
| [jeepney](https://gitlab.com/takluyver/jeepney) | Reading buttons and texts of Linux programs over D-Bus; in the setup files for Linux | MIT, Copyright (c) 2017 Thomas Kluyver |
| [PyObjC](https://github.com/ronaldoussoren/pyobjc) | Mouse, keyboard, windows and buttons on a Mac; in the setup files for Mac | MIT, Copyright 2002, 2003 Bill Bumgarner, Ronald Oussoren, Steve Majewski, Lele Gaifax and others |
| [AppImage type2-runtime](https://github.com/AppImage/type2-runtime) | The part of `JARVIS-Linux.AppImage` that opens it | MIT, Copyright (c) 2004-23 Simon Peter and contributors; contains squashfuse, libfuse, zstd, zlib and musl |
| [Vosk](https://github.com/alphacep/vosk-api) | Hears short English commands on the PC without the internet; in the setup files | Apache License 2.0, Copyright 2019 Alpha Cephei Inc. Its library contains [Kaldi](https://github.com/kaldi-asr/kaldi) and [OpenFst](https://www.openfst.org) (Apache License 2.0) and [OpenBLAS](https://github.com/OpenMathLib/OpenBLAS) (BSD 3-Clause); on Windows the runtime of MinGW-w64 and GCC (GPL 3 with the GCC Runtime Library Exception) goes with it. It brings [srt](https://github.com/cdown/srt) (MIT), [tqdm](https://github.com/tqdm/tqdm) (MIT and MPL 2.0) and [requests](https://github.com/psf/requests) (Apache License 2.0) |
| [vosk-model-small-en-us-0.15](https://alphacephei.com/vosk/models) | The English words for it. Not in the setup files: JARVIS fetches it from its makers when you first talk to the PC | Apache License 2.0, Alpha Cephei Inc. |

The text of the Apache License 2.0 is in [packaging/Apache-2.0.txt](packaging/Apache-2.0.txt) and in the setup files.

Libraries that are installed as packages keep their own licences, listed in
`apps/desktop/pyproject.toml` and `apps/mobile/package.json`.

## MIT License (Opensky, Freefall, Atoll, Feather)

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

## ISC License (Lucide)

Permission to use, copy, modify, and/or distribute this software for any purpose with or
without fee is hereby granted, provided that the above copyright notice and this
permission notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES WITH REGARD TO
THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS. IN NO
EVENT SHALL THE AUTHOR BE LIABLE FOR ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL
DAMAGES OR ANY DAMAGES WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER
IN AN ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF OR IN
CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.
