const Auth = {
    // API endpoint root
    apiRoot: 'http://127.0.0.1:8000',

    // Register a new officer
    async register(username, password) {
        try {
            const response = await fetch(`${this.apiRoot}/auth/register`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({ username, password })
            });
            if (response.ok) {
                return true;
            }
            return false;
        } catch (error) {
            console.error('Registration error:', error);
            return false;
        }
    },

    // Login an officer
    async login(username, password) {
        try {
            const response = await fetch(`${this.apiRoot}/auth/login`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({ username, password })
            });
            if (response.ok) {
                const data = await response.json();
                if (data.status === 'success') {
                    localStorage.setItem('auth_token', data.token);
                    localStorage.setItem('auth_username', data.username);
                    localStorage.setItem('auth_role', data.role);
                    return true;
                }
            }
            return false;
        } catch (error) {
            console.error('Login error:', error);
            return false;
        }
    },

    // Check if user is authenticated
    isAuthenticated() {
        return !!localStorage.getItem('auth_token');
    },

    // Get current username
    getUsername() {
        return localStorage.getItem('auth_username') || 'Unknown Officer';
    },

    // Check if user is admin
    isAdmin() {
        return localStorage.getItem('auth_role') === 'admin';
    },

    // Get auth headers for fetch requests
    getAuthHeaders() {
        const token = localStorage.getItem('auth_token');
        return token ? { 'Authorization': `Bearer ${token}` } : {};
    },

    // Logout officer
    async logout() {
        const token = localStorage.getItem('auth_token');
        if (token) {
            try {
                await fetch(`${this.apiRoot}/auth/logout`, {
                    method: 'POST',
                    headers: {
                        'Authorization': `Bearer ${token}`
                    }
                });
            } catch (error) {
                console.error('Logout request error:', error);
            }
        }
        localStorage.removeItem('auth_token');
        localStorage.removeItem('auth_username');
        localStorage.removeItem('auth_role');
        window.location.href = 'login.html';
    }
};