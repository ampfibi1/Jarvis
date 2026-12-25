// The QR reader for browsers without their own (iPhone) is one WebAssembly file. JARVIS
// serves it itself; the library would load it from another company's server.
import { copyFileSync } from 'node:fs';

const at = (path) => new URL(`../${path}`, import.meta.url);
copyFileSync(at('node_modules/zxing-wasm/dist/reader/zxing_reader.wasm'), at('public/zxing_reader.wasm'));
