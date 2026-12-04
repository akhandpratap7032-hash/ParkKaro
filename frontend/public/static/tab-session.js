(function (global) {
  const TAB_TOKEN_KEY = 'pk_tab_token';
  const TAB_USER_KEY = 'pk_tab_user';
  const TAB_LOGOUT_KEY = 'pk_tab_logged_out';
  const SHARED_TOKEN_KEY = 'parkkaro_token';
  const SHARED_USER_KEY = 'parkkaro_user';

  function getTabToken() {
    try {
      const tabTok = sessionStorage.getItem(TAB_TOKEN_KEY);
      if (tabTok) return tabTok;
      if (sessionStorage.getItem(TAB_LOGOUT_KEY) === '1') return '';
      const sharedTok = localStorage.getItem(SHARED_TOKEN_KEY) || '';
      if (sharedTok) {
        sessionStorage.setItem(TAB_TOKEN_KEY, sharedTok);
        const sharedUser = localStorage.getItem(SHARED_USER_KEY);
        if (sharedUser && !sessionStorage.getItem(TAB_USER_KEY)) {
          sessionStorage.setItem(TAB_USER_KEY, sharedUser);
        }
      }
      return sharedTok;
    } catch (_) {
      return '';
    }
  }

  function getTabUser() {
    try {
      const rawTab = sessionStorage.getItem(TAB_USER_KEY);
      if (rawTab) return JSON.parse(rawTab);
      if (sessionStorage.getItem(TAB_LOGOUT_KEY) === '1') return null;
      const rawShared = localStorage.getItem(SHARED_USER_KEY);
      if (rawShared) {
        sessionStorage.setItem(TAB_USER_KEY, rawShared);
        return JSON.parse(rawShared);
      }
      return null;
    } catch (_) {
      return null;
    }
  }

  function setTabSession(token, user) {
    try {
      sessionStorage.removeItem(TAB_LOGOUT_KEY);
      if (token) {
        sessionStorage.setItem(TAB_TOKEN_KEY, token);
        localStorage.setItem(SHARED_TOKEN_KEY, token);
      }
      if (user) {
        const serialized = JSON.stringify(user);
        sessionStorage.setItem(TAB_USER_KEY, serialized);
        localStorage.setItem(SHARED_USER_KEY, serialized);
      }
    } catch (_) {}
  }

  function updateTabUser(user) {
    try {
      if (!user) return;
      sessionStorage.setItem(TAB_USER_KEY, JSON.stringify(user));
    } catch (_) {}
  }

  function clearCurrentTabOnly() {
    try {
      sessionStorage.removeItem(TAB_TOKEN_KEY);
      sessionStorage.removeItem(TAB_USER_KEY);
      sessionStorage.setItem(TAB_LOGOUT_KEY, '1');
    } catch (_) {}
  }

  function clearTabSession() {
    clearCurrentTabOnly();
    try {
      localStorage.removeItem(SHARED_TOKEN_KEY);
      localStorage.removeItem(SHARED_USER_KEY);
    } catch (_) {}
  }

  function isTabLoggedOut() {
    try {
      return sessionStorage.getItem(TAB_LOGOUT_KEY) === '1' && !sessionStorage.getItem(TAB_TOKEN_KEY);
    } catch (_) {
      return false;
    }
  }

  function authHeaders(extra) {
    const headers = Object.assign({}, extra || {});
    const tok = getTabToken();
    if (tok) headers['Authorization'] = `Bearer ${tok}`;
    return headers;
  }

  function pinFromMeResponse(meData) {
    if (!meData) return null;
    const user = meData.user || meData;
    const tok = meData.token || getTabToken();
    try {
      sessionStorage.removeItem(TAB_LOGOUT_KEY);
      if (tok) sessionStorage.setItem(TAB_TOKEN_KEY, tok);
      if (user) sessionStorage.setItem(TAB_USER_KEY, JSON.stringify(user));
    } catch (_) {}
    return user;
  }

  async function openWithCookieSync(event, targetUrl) {
    if (event) event.preventDefault();
    const tok = getTabToken();
    if (tok) {
      try {
        await fetch('/api/auth/sync-cookie', {
          method: 'POST',
          credentials: 'include',
          headers: { 'Authorization': `Bearer ${tok}` },
        });
      } catch (_) {}
    }
    window.location.href = targetUrl;
    return false;
  }

  global.ParkKaroSession = {
    getTabToken,
    getTabUser,
    setTabSession,
    updateTabUser,
    clearCurrentTabOnly,
    clearTabSession,
    isTabLoggedOut,
    authHeaders,
    pinFromMeResponse,
    openWithCookieSync,
  };
})(window);
