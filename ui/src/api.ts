// Мост к Python (pywebview js_api). В браузере dev/serve.py подставляет тот же
// window.pywebview.api поверх POST /api/<method>.
export type Status = 'connecting' | 'online' | 'reconnecting' | 'stopped' | 'unauthorized' | 'disconnecting' | 'closing';
export interface LogEntry { id: number; ts: number; kind: 'log' | 'status' | 'error'; text: string }
export interface Message { id: number; ts: number; text: string }
export interface State {
  status: Status;
  active: boolean;
  url: string;
  exec: { available: boolean; enabled: boolean; mode: string | null; workspace: string | null; shell: string | null };
  pointer: { supported: boolean; enabled: boolean; active: boolean };
  log: LogEntry[];
  messages: Message[];
  cursor: number;
}
interface PyApi {
  version(): Promise<string>;
  state(since: number): Promise<State>;
  connect(url: string, token: string): Promise<{ ok: boolean; error?: string }>;
  disconnect(): Promise<{ ok: boolean }>;
  set_exec(value: boolean): Promise<{ ok: boolean; enabled: boolean }>;
  set_pointer(value: boolean): Promise<{ ok: boolean; enabled: boolean }>;
  clear_log(): Promise<{ ok: boolean }>;
}
declare global { interface Window { pywebview?: { api: PyApi } } }

export function ready(): Promise<PyApi> {
  return new Promise((resolve) => {
    if (window.pywebview?.api) return resolve(window.pywebview.api);
    window.addEventListener('pywebviewready', () => resolve(window.pywebview!.api), { once: true });
  });
}
