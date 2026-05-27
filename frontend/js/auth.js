// ── API Base URL: Works for both file:// and http:// ─────────────────────────
// Agar frontend http://127.0.0.1:8000 se khuli ho to '' (same-origin), warna 8000 pe point karo
const API_BASE_URL = (
    window.location.hostname === '127.0.0.1' ||
    window.location.hostname === 'localhost'
)
    ? 'http://127.0.0.1:8000'
    : 'http://127.0.0.1:8000';   // Always point to backend — handles file:// protocol too

const Auth = {
    getToken:    () => localStorage.getItem('aegis_token'),
    getUsername: () => localStorage.getItem('aegis_username'),
    getRole:     () => localStorage.getItem('aegis_role'),

    isAuthenticated: () => !!localStorage.getItem('aegis_token'),
    isAdmin:         () => localStorage.getItem('aegis_role') === 'admin',

    // ── Login ─────────────────────────────────────────────────────────────────
    login: async (username, password) => {
        try {
            const response = await fetch(`${API_BASE_URL}/auth/login`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ username, password })
            });

            if (response.ok) {
                const data = await response.json();
                localStorage.setItem('aegis_token',    data.token);
                localStorage.setItem('aegis_username', data.username);
                localStorage.setItem('aegis_role',     data.role);
                return true;
            }
            return false;
        } catch (error) {
            console.error('Login error:', error);
            // Network error — backend probably not running
            return false;
        }
    },

    // ── Register ──────────────────────────────────────────────────────────────
    register: async (username, password) => {
        try {
            const response = await fetch(`${API_BASE_URL}/auth/register`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ username, password })
            });
            return response.ok;
        } catch (error) {
            console.error('Register error:', error);
            return false;
        }
    },

    // ── Logout ────────────────────────────────────────────────────────────────
    logout: async () => {
        const token = Auth.getToken();
        if (token) {
            try {
                await fetch(`${API_BASE_URL}/auth/logout`, {
                    method: 'POST',
                    headers: { 'Authorization': `Bearer ${token}` }
                });
            } catch (e) {
                console.error('Logout error:', e);
            }
        }
        Auth._clearStorage();
        window.location.href = 'login.html';
    },

    // ── Clear local storage ───────────────────────────────────────────────────
    _clearStorage: () => {
        localStorage.removeItem('aegis_token');
        localStorage.removeItem('aegis_username');
        localStorage.removeItem('aegis_role');
    },

    // ── Auth Headers ─────────────────────────────────────────────────────────
    getAuthHeaders: () => {
        const token = Auth.getToken();
        return token ? { 'Authorization': `Bearer ${token}` } : {};
    },

    // ── Handle 401 responses from any API call ────────────────────────────────
    // Call this whenever you get a 401 — it will clear storage and redirect to login
    handleUnauthorized: () => {
        console.warn('Session expired or unauthorized — redirecting to login');
        Auth._clearStorage();
        // Small delay so any toast can show first
        setTimeout(() => {
            window.location.href = 'login.html';
        }, 800);
    },
};

// ── Auto-redirect to login if token missing (on protected pages) ─────────────
// Only runs on index.html / admin.html (not on login/register pages themselves)
(function checkAuth() {
    const isAuthPage = window.location.pathname.includes('login') ||
                       window.location.pathname.includes('register');
    if (!isAuthPage && !Auth.isAuthenticated()) {
        window.location.href = 'login.html';
    }
})();

// ── Global fetch interceptor: auto-handle 401 on any API response ─────────────
// Wraps window.fetch so that any 401 from the backend triggers auto-logout
(function patchFetch() {
    const _original = window.fetch;
    window.fetch = async function(...args) {
        const response = await _original.apply(this, args);
        // Only intercept API calls, not external CDN requests
        const url = (typeof args[0] === 'string') ? args[0] : (args[0]?.url || '');
        if (url.startsWith(API_BASE_URL) && response.status === 401) {
            const isAuthPage = window.location.pathname.includes('login') ||
                               window.location.pathname.includes('register');
            if (!isAuthPage) {
                // Show a toast if possible
                if (typeof toast === 'function') {
                    toast('⚠️ Session expired — redirecting to login...', 'error');
                }
                Auth.handleUnauthorized();
            }
        }
        return response;
    };
})();
