import * as SecureStore from 'expo-secure-store';

/** Where the pairing key is kept: Android Keystore / iOS Keychain. */
const OPTS: SecureStore.SecureStoreOptions = {
  // Keystore-backed on Android; on iOS only readable while unlocked, never synced.
  keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY,
};

export const getItem = (key: string): Promise<string | null> => SecureStore.getItemAsync(key, OPTS);
export const setItem = (key: string, value: string): Promise<void> =>
  SecureStore.setItemAsync(key, value, OPTS);
export const deleteItem = (key: string): Promise<void> => SecureStore.deleteItemAsync(key, OPTS);
