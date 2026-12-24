/** The recording type for browsers: MP4 where possible, as on phones. Unused elsewhere. */
export function webRecordingType(
  recorder: { isTypeSupported?: (t: string) => boolean } | undefined = (
    globalThis as { MediaRecorder?: { isTypeSupported?: (t: string) => boolean } }
  ).MediaRecorder,
): string {
  const types = ['audio/mp4', 'audio/webm', 'audio/ogg'];
  return types.find((t) => recorder?.isTypeSupported?.(t)) ?? 'audio/webm';
}
