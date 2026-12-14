import { useSyncExternalStore } from 'react';

import { initialState, reducer, type Action, type AppState } from './reducer';

/** Tiny dependency-free store: pure reducer + useSyncExternalStore. */
export function createStore(init: AppState = initialState) {
  let state = init;
  const listeners = new Set<() => void>();
  return {
    getState: () => state,
    dispatch(action: Action) {
      const next = reducer(state, action);
      if (next === state) return;
      state = next;
      for (const l of [...listeners]) l();
    },
    subscribe(fn: () => void) {
      listeners.add(fn);
      return () => {
        listeners.delete(fn);
      };
    },
  };
}

export type Store = ReturnType<typeof createStore>;

export const store = createStore();

/** Subscribe a component to a slice of the store. The selector must return a stable value. */
export function useAppState<T>(selector: (s: AppState) => T): T {
  return useSyncExternalStore(
    store.subscribe,
    () => selector(store.getState()),
    () => selector(store.getState()),
  );
}
