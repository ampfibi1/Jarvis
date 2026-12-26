// app.json, and where the Android app gets its small updates from (relay/app.mjs).
//
// Every update is signed; certs/updates.pem is the public half of that key and is built into
// the app. Without that file, as in a fork, the app takes no updates at all.
// `runtime` in native.json is the generation of the Android parts: see scripts/native.mjs.
const { existsSync } = require('node:fs');
const { resolve } = require('node:path');

const { runtime } = require('./native.json');

module.exports = ({ config }) => {
  // The two variables are for the test on an emulator (scripts/android/try_update.py).
  const certificate = process.env.JARVIS_UPDATE_CERT || './certs/updates.pem';
  const url =
    process.env.JARVIS_UPDATE_URL || 'https://jarvis-relay.abdullahtamjid189.workers.dev/app/update';
  const signed = existsSync(resolve(__dirname, certificate));
  return {
    ...config,
    runtimeVersion: runtime,
    updates: signed
      ? {
          enabled: true,
          url,
          checkAutomatically: 'ON_LOAD',
          fallbackToCacheTimeout: 0, // never wait for it: it starts the next time
          codeSigningCertificate: certificate,
          codeSigningMetadata: { keyid: 'main', alg: 'rsa-v1_5-sha256' },
        }
      : { enabled: false },
  };
};
