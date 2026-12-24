const preset = require('jest-expo/jest-preset');

/** @type {import('jest').Config} */
module.exports = {
  preset: 'jest-expo',
  testMatch: ['<rootDir>/__tests__/**/*.test.ts?(x)'],
  // The @noble libraries are published as ES modules only.
  transformIgnorePatterns: preset.transformIgnorePatterns.map((p) => p.replace('(?!', '(?!@noble/|')),
};
