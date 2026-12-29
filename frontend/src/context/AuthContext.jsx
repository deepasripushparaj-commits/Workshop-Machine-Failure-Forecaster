import { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { apiRequest, getToken, setToken } from '../api/client';

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  const loadMe = useCallback(async () => {
    const token = getToken();
    if (!token) {
      setUser(null);
      setLoading(false);
      return;
    }
    try {
      const data = await apiRequest('/auth/me');
      setUser(data.user);
    } catch {
      setToken(null);
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadMe();
    const onUnauthorized = () => {
      setUser(null);
    };
    window.addEventListener('wmff:unauthorized', onUnauthorized);
    return () => window.removeEventListener('wmff:unauthorized', onUnauthorized);
  }, [loadMe]);

  const login = async (email, password, selectedRole) => {
    const data = await apiRequest('/auth/login', {
      method: 'POST',
      body: { email, password, selected_role: selectedRole },
    });
    setToken(data.access_token);
    setUser(data.user);
    return data.user;
  };

  const register = async ({ full_name, email, selected_role, password, confirm_password }) => {
    return apiRequest('/auth/register', {
      method: 'POST',
      body: { full_name, email, selected_role, password, confirm_password },
    });
  };

  const logout = async () => {
    try {
      await apiRequest('/auth/logout', { method: 'POST' });
    } catch {
      // still clear client session
    }
    setToken(null);
    setUser(null);
  };

  const hasRole = (...roles) => {
    if (!user) return false;
    return roles.includes(user.role_name);
  };

  return (
    <AuthContext.Provider value={{ user, loading, login, register, logout, refreshUser: loadMe, hasRole }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
