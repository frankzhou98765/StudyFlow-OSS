import { accountUser } from './accountState';
import { userStorage } from './userStorage';
import { workspaceApi, type StudySet } from './workspaceApi';

const entryKey = 'zhixu.public-entry.v1';
type Entry = { goal: string; key: string; created: number; owner?: string; setId?: string };

function readEntry(): Entry | null {
  try {
    const value = JSON.parse(sessionStorage.getItem(entryKey) || 'null') as Entry | null;
    if (value && typeof value.goal === 'string' && value.goal.trim() && value.goal.length <= 600 &&
        typeof value.key === 'string' && /^[a-f0-9-]{36}$/.test(value.key) &&
        Number.isFinite(value.created) && Date.now() - value.created < 30 * 60 * 1000 && value.created <= Date.now() &&
        (!value.owner || typeof value.owner === 'string') && (!value.setId || typeof value.setId === 'string')) return value;
  } catch { /* An unavailable or expired browser draft must not prevent sign-in. */ }
  clearPublicGoal();
  return null;
}

export function clearPublicGoal() {
  try { sessionStorage.removeItem(entryKey); } catch { /* Nothing to carry over. */ }
}

export function rememberPublicGoal(text: string) {
  const goal = text.trim().slice(0, 600);
  if (!goal) { clearPublicGoal(); return; }
  const previous = readEntry();
  // Reuse the request receipt if a response was lost, rather than creating a second learning set.
  if (previous?.goal === goal && (!previous.owner || previous.owner === accountUser.value?.id)) return;
  sessionStorage.setItem(entryKey, JSON.stringify({ goal, key: crypto.randomUUID(), created: Date.now(),owner:accountUser.value?.id } satisfies Entry));
}

export function hasOwnedPublicGoal(): boolean {
  const entry = readEntry();
  return !!entry && !!accountUser.value && entry.owner === accountUser.value.id;
}

export async function preparePublicGoal(): Promise<string | null> {
  const entry = readEntry(), owner = accountUser.value?.id;
  if (!entry || !owner) return null;
  if (entry.owner && entry.owner !== owner) { clearPublicGoal(); return null; }
  entry.owner = owner;
  sessionStorage.setItem(entryKey, JSON.stringify(entry));
  if (!entry.setId) {
    let set: StudySet;
    try {
      set = await workspaceApi<StudySet>('/study-sets', 'POST', {
        name: entry.goal.slice(0, 28), subject: '', description: entry.goal,
      }, entry.key);
    } catch (error) {
      if (error instanceof TypeError || error instanceof SyntaxError) throw new Error('连接暂时中断，目标已保留。请重试进入学习空间。');
      throw error;
    }
    if(accountUser.value?.id!==owner)throw new Error('学习空间已切换，请重新进入。');
    entry.setId = set.id;
    sessionStorage.setItem(entryKey, JSON.stringify(entry));
  }
  // This is a draft, never an automatic model request. Existing drafts are not overwritten.
  const key = `zhixu.chat.${entry.setId}.input.new`;
  if (!userStorage.getItem(key)) userStorage.setItem(key, entry.goal);
  clearPublicGoal();
  return `/sets/${encodeURIComponent(entry.setId)}/chat`;
}

/** Only accept same-origin paths; authentication and action pages cannot be return destinations. */
export function safeReturnPath(value: unknown): string {
  if (typeof value !== 'string' || value.length > 4096 || !value.startsWith('/') ||
      value.startsWith('//') || /[\\\u0000-\u001f\u007f]/.test(value)) return '/';
  try {
    const url = new URL(value, location.origin);
    if (url.origin !== location.origin || /^\/(login|register|recover|account-action)(\/|$)/.test(url.pathname)) return '/';
    return url.pathname + url.search + url.hash;
  } catch { return '/'; }
}

/** The guest location is a cancel destination, never the destination after changing accounts. */
export function guestLoginPath(returnTo: string): string {
  return '/login?guest_return=' + encodeURIComponent(safeReturnPath(returnTo));
}

export function guestLocation(kind: 'return' | 'set', id = accountUser.value?.id, path?: string): string {
  if (!id) return '/';
  const key = 'zhixu.guest-' + kind + '.' + id;
  try {
    if (path) sessionStorage.setItem(key, safeReturnPath(path));
    return safeReturnPath(sessionStorage.getItem(key));
  } catch { return '/'; }
}
export function guestRegisterPath(returnTo: string): string {
  const set = safeReturnPath(returnTo).split(/[?#]/,1)[0] === '/settings' ? guestLocation('set') : '/';
  if (set !== '/') returnTo = set;
  return '/register?guest_return=' + encodeURIComponent(safeReturnPath(returnTo));
}
