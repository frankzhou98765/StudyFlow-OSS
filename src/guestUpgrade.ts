import { safeReturnPath } from './publicEntry';

// This tab may lose the response or its cookie. Only a server identity can resolve the intent.
const key = 'zhixu.guest-upgrade.v1';
export interface GuestUpgrade { id: string; returnTo: string; submitted: boolean; username: string; ordinary?: true }
export function readUpgrade(): GuestUpgrade | null {
  try {
    const value = JSON.parse(sessionStorage.getItem(key) || 'null');
    if (value && typeof value.id === 'string' && /^[a-f0-9]{32}$/.test(value.id)
      && typeof value.submitted === 'boolean' && typeof value.username === 'string') {
      return { id: value.id, returnTo: safeReturnPath(value.returnTo), submitted: value.submitted, username: value.username, ...(value.ordinary === true ? {ordinary: true} : {}) };
    }
  }catch{ /* A malformed marker cannot supply an identity. */ }
  return null;
}
export function storeUpgrade(intent: GuestUpgrade | null) {
  try {
    if (intent) sessionStorage.setItem(key, JSON.stringify(intent));
    else sessionStorage.removeItem(key);
  } catch { /* The explicit guest ID and the server receipt still bind this request. */ }
}
