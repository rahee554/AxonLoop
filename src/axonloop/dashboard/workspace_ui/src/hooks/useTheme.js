// Appearance preferences hook (theme, density, accent). Re-renders when any preference or the OS scheme changes.
import {useSyncExternalStore} from 'react';
import {subscribePrefs, prefsVersion, getPrefs, resolvedTheme, setPrefs} from '../theme.js';

export function usePrefs() {
  useSyncExternalStore(subscribePrefs, prefsVersion);
  return {...getPrefs(), resolved: resolvedTheme(), set: setPrefs};
}
export const useTheme = usePrefs;
