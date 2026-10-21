const csrf = () => document.cookie.split('; ').find((part) => part.startsWith('pitch_csrf='))?.split('=').slice(1).join('=') || '';

export async function api(path, options = {}) {
    const headers = new Headers(options.headers || {});
    if (options.body && !(options.body instanceof FormData)) headers.set('Content-Type', 'application/json');
    if (!['GET', 'HEAD'].includes((options.method || 'GET').toUpperCase())) headers.set('X-CSRF-Token', decodeURIComponent(csrf()));
    const response = await fetch(path.startsWith('/api') ? path : `/api${path}`, {
        credentials: 'same-origin', ...options, headers,
    });
    if (response.status === 204) return null;
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.detail || `Request failed (${response.status})`);
    return payload;
}

export const json = (method, value) => ({ method, body: JSON.stringify(value) });