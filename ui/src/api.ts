// Мост к Python (pywebview js_api). В браузере dev/serve.py подставляет тот же
// window.pywebview.api поверх POST /api/<method>.
export type Status = 'connecting' | 'online' | 'reconnecting' | 'stopped' | 'unauthorized' | 'disconnecting' | 'closing';
export interface LogEntry { id: number; ts: number; kind: 'log' | 'status' | 'error'; text: string }
export interface Message { id: number; ts: number; text: string }
export interface State {
  status: Status;
  active: boolean;
  url: string;
  exec: {
    available: boolean; enabled: boolean;
    commands: boolean; files: boolean; files_scope: 'all' | 'workspace' | null;
    commands_scope: 'all' | 'workspace' | null;
    screen: boolean; screen_supported: boolean;
    workspace: string | null; shell: string | null; max_timeout: number | null; protected: string[];
    hard: string[]; unlocked: string[];
  };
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
  set_perm(name: 'commands' | 'files' | 'screen' | 'pointer', value: boolean): Promise<{ ok: boolean }>;
  set_files_scope(scope: string): Promise<{ ok: boolean }>;
  set_commands_scope(scope: string): Promise<{ ok: boolean }>;
  choose_folder(): Promise<{ ok: boolean; workspace?: string; error?: string; cancelled?: boolean }>;
  open_folder(): Promise<{ ok: boolean }>;
  unlock_builtin(path: string): Promise<{ ok: boolean; path?: string; error?: string }>;
  unlock_pick(kind: 'folder' | 'file'): Promise<{ ok: boolean; path?: string; error?: string; cancelled?: boolean }>;
  lock_path(path: string): Promise<{ ok: boolean }>;
  clear_log(): Promise<{ ok: boolean }>;
}
declare global { interface Window { pywebview?: { api: PyApi } } }

export function ready(): Promise<PyApi> {
  return new Promise((resolve) => {
    if (window.pywebview?.api) return resolve(window.pywebview.api);
    window.addEventListener('pywebviewready', () => resolve(window.pywebview!.api), { once: true });
  });
}
