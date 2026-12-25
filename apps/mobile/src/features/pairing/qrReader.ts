export type Found = { rawValue: string }[];
export type Reader = { detect(from: HTMLVideoElement): Promise<Found> };

/** The QR reader that comes with JARVIS, for browsers without their own. Loaded only then. */
export async function ourReader(): Promise<Reader> {
  const { BarcodeDetector, prepareZXingModule } = await import('barcode-detector/ponyfill');
  // From this address, never from another company's server (copied by scripts/qr-reader.mjs).
  prepareZXingModule({ overrides: { locateFile: (file: string) => `/${file}` } });
  return new BarcodeDetector({ formats: ['qr_code'] });
}
