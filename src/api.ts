import {accountHeaders,accountUser,sameWorkspace} from './accountState';
export async function api<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const owner=accountUser.value?.id;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 180000);
  try {
    const response = await fetch(`/api${path}`, {method, headers: {'Content-Type': 'application/json',...accountHeaders()}, body: body ? JSON.stringify(body) : undefined, signal: controller.signal});
    const data = await response.json();
    if(!sameWorkspace(owner||''))throw new Error('当前学习空间已切换，请重新打开。');
    if (!response.ok) {
      if(response.status===401&&accountUser.value)window.dispatchEvent(new Event('zhixu.auth-required'));
      const detail = data.detail;
      throw new Error(typeof detail === 'string' ? detail : Array.isArray(detail) ? detail.map(x => x.msg).join('；') : '请求失败，请重试');
    }
    return data;
  } catch (error) {
    if (error instanceof TypeError) throw new Error('无法连接本地服务，请确认后端已启动后重试。');
    if (error instanceof DOMException && error.name === 'AbortError') throw new Error('请求超时，请稍后重试。');
    throw error;
  } finally { clearTimeout(timer); }
}
