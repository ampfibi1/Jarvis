import { Platform } from 'react-native';

export const IS_ANDROID: boolean =
  Platform.OS === 'android' ||
  (Platform.OS === 'web' && typeof navigator !== 'undefined' && /android/i.test(navigator.userAgent));

/** The language this phone is set to, for when JARVIS is not set to one. */
export function phoneLanguage(): string {
  const own = Platform.OS === 'web' && typeof navigator !== 'undefined' ? navigator.language : undefined;
  return own || Intl.DateTimeFormat().resolvedOptions().locale || 'en-US';
}
