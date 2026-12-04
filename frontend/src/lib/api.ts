import {
  ParkingSpot,
  Booking,
  RushPrediction,
  UserProfile,
  AuthResponse,
  AuthUser,
  UserDashboardData,
  DevDbStatus,
  DevLoginAttemptsResponse,
  DevServerHealth,
  DevLogsResponse,
  DevUsersResponse,
} from "@/types";
import { supabase } from "./supabaseClient";

function getApiBaseUrl(): string {
  if (process.env.NEXT_PUBLIC_API_URL) return process.env.NEXT_PUBLIC_API_URL;
  if (typeof window !== "undefined" && window.location.hostname === "localhost") {
    return "http://localhost:8000";
  }
  return "http://127.0.0.1:8000";
}

const API_BASE_URL = getApiBaseUrl();

const TAB_TOKEN_KEY = "pk_tab_token";
const TAB_USER_KEY = "pk_tab_user";
const TAB_LOGOUT_KEY = "pk_tab_logged_out";
const SHARED_TOKEN_KEY = "parkkaro_token";
const SHARED_USER_KEY = "parkkaro_user";

function getTabToken(): string {
  if (typeof window === "undefined") return "";
  try {
    const tabTok = sessionStorage.getItem(TAB_TOKEN_KEY);
    if (tabTok) return tabTok;
    if (sessionStorage.getItem(TAB_LOGOUT_KEY) === "1") return "";
    const sharedTok = localStorage.getItem(SHARED_TOKEN_KEY) || "";
    if (sharedTok) {
      sessionStorage.setItem(TAB_TOKEN_KEY, sharedTok);
      const sharedUser = localStorage.getItem(SHARED_USER_KEY);
      if (sharedUser && !sessionStorage.getItem(TAB_USER_KEY)) {
        sessionStorage.setItem(TAB_USER_KEY, sharedUser);
      }
    }
    return sharedTok;
  } catch {
    return "";
  }
}

function setTabSession(token?: string | null, user?: unknown): void {
  if (typeof window === "undefined") return;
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
  } catch {}
}

function clearCurrentTabOnly(): void {
  if (typeof window === "undefined") return;
  try {
    sessionStorage.removeItem(TAB_TOKEN_KEY);
    sessionStorage.removeItem(TAB_USER_KEY);
    sessionStorage.setItem(TAB_LOGOUT_KEY, "1");
  } catch {}
}

function clearTabSession(): void {
  clearCurrentTabOnly();
  if (typeof window === "undefined") return;
  try {
    localStorage.removeItem(SHARED_TOKEN_KEY);
    localStorage.removeItem(SHARED_USER_KEY);
  } catch {}
}

function isTabLoggedOut(): boolean {
  if (typeof window === "undefined") return false;
  try {
    return sessionStorage.getItem(TAB_LOGOUT_KEY) === "1" && !sessionStorage.getItem(TAB_TOKEN_KEY);
  } catch {
    return false;
  }
}

function withTabAuthHeaders(extra: Record<string, string> = {}): Record<string, string> {
  const headers: Record<string, string> = { ...extra };
  const tok = getTabToken();
  if (tok) headers["Authorization"] = `Bearer ${tok}`;
  return headers;
}

function pinTabSessionFromMe(data: { token?: string | null; user?: unknown } | null): void {
  if (typeof window === "undefined" || !data) return;
  try {
    sessionStorage.removeItem(TAB_LOGOUT_KEY);
    if (data.token) sessionStorage.setItem(TAB_TOKEN_KEY, data.token);
    const u = data.user || data;
    if (u) sessionStorage.setItem(TAB_USER_KEY, JSON.stringify(u));
  } catch {}
}

export async function fetchHealth() {
  const res = await fetch(`${API_BASE_URL}/api/health`);
  if (!res.ok) throw new Error("Backend unavailable");
  return res.json();
}

export async function fetchSpots(city?: string): Promise<ParkingSpot[]> {
  const url = city && city !== "All"
    ? `${API_BASE_URL}/api/spots?city=${encodeURIComponent(city)}`
    : `${API_BASE_URL}/api/spots`;
  const res = await fetch(url);
  if (!res.ok) throw new Error("Failed to fetch spots");
  return res.json();
}

export async function fetchSpotById(spotId: number): Promise<ParkingSpot> {
  const res = await fetch(`${API_BASE_URL}/api/spots/${spotId}`);
  if (!res.ok) throw new Error("Spot not found");
  return res.json();
}

export async function fetchNearestSpots(
  lat: number,
  lng: number,
  vehicleType: "car" | "bike" | "all" = "all",
  limit: number = 5
): Promise<ParkingSpot[]> {
  const res = await fetch(
    `${API_BASE_URL}/api/nearest?latitude=${lat}&longitude=${lng}&vehicle_type=${vehicleType}&limit=${limit}`
  );
  if (!res.ok) throw new Error("Failed to fetch nearest spots");
  return res.json();
}

export async function fetchActiveBookings(): Promise<Booking[]> {
  if (isTabLoggedOut()) return [];
  const res = await fetch(`${API_BASE_URL}/api/bookings`, {
    headers: withTabAuthHeaders(),
    credentials: "include",
  });
  if (!res.ok) throw new Error("Failed to fetch bookings");
  return res.json();
}

export async function createBooking(data: {
  spot_id: number;
  user_name: string;
  vehicle_type: "car" | "bike";
  duration_hours: number;
}): Promise<Booking> {
  const res = await fetch(`${API_BASE_URL}/api/book`, {
    method: "POST",
    headers: withTabAuthHeaders({ "Content-Type": "application/json" }),
    credentials: "include",
    body: JSON.stringify(data),
  });
  if (!res.ok) {
    const error = await res.json().catch(() => ({ detail: "Booking failed" }));
    throw new Error(error.detail || "Booking failed");
  }
  return res.json();
}

export async function endBooking(bookingId: number): Promise<{ message: string; status: string }> {
  const res = await fetch(`${API_BASE_URL}/api/bookings/${bookingId}/end`, {
    method: "POST",
    headers: withTabAuthHeaders(),
    credentials: "include",
  });
  if (!res.ok) throw new Error("Failed to end booking");
  return res.json();
}

export async function predictRush(
  spotId: number,
  hour: number,
  dayOfWeek: number
): Promise<RushPrediction> {
  const res = await fetch(
    `${API_BASE_URL}/api/predict-rush?spot_id=${spotId}&hour=${hour}&day_of_week=${dayOfWeek}`
  );
  if (!res.ok) throw new Error("Failed to predict rush");
  return res.json();
}

// ==================== Verified Driver Auth Functions ====================

export async function signUpUser(data: {
  full_name: string;
  email: string;
  phone_number?: string;
  vehicle_number?: string;
  password: string;
}): Promise<AuthResponse> {
  const res = await fetch(`${API_BASE_URL}/api/auth/signup`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify(data),
  });
  const resData = await res.json();
  if (!res.ok) throw new Error(resData.detail || "Sign up failed");
  return resData;
}

export async function verifyUserAccount(
  email: string,
  verificationCode: string
): Promise<AuthResponse> {
  const res = await fetch(`${API_BASE_URL}/api/auth/verify`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ email, verification_code: verificationCode }),
  });
  const resData = await res.json();
  if (!res.ok) throw new Error(resData.detail || "Verification failed");
  setTabSession(resData.token, resData.user || resData);
  return resData;
}

export async function loginUser(
  emailOrPhone: string,
  password: string
): Promise<AuthResponse> {
  const res = await fetch(`${API_BASE_URL}/api/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ email_or_phone: emailOrPhone, password }),
  });
  const resData = await res.json();
  if (!res.ok) throw new Error(resData.detail || "Login failed");
  if (resData.is_verified !== false) {
    setTabSession(resData.token, resData.user || resData);
  }
  return resData;
}

export async function fetchCurrentUser(token?: string): Promise<UserProfile> {
  const headers = token ? { Authorization: `Bearer ${token}` } : withTabAuthHeaders();
  const res = await fetch(`${API_BASE_URL}/api/auth/me`, {
    headers,
    credentials: "include",
  });
  if (!res.ok) throw new Error("Session invalid or expired");
  return res.json();
}

// ==================== RBAC & Dashboard Functions ====================

export async function signup(payload: {
  email: string;
  password: string;
  full_name?: string;
}): Promise<AuthUser> {
  const res = await fetch(`${API_BASE_URL}/api/auth/signup`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify(payload),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || "Signup failed");
  return data;
}

export function getBackendOrigin(): string {
  return API_BASE_URL;
}

export async function login(payload: {
  email?: string;
  email_or_phone?: string;
  password: string;
}): Promise<AuthUser> {
  const res = await fetch(`${API_BASE_URL}/api/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify(payload),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || "Invalid credentials");
  if (data.is_verified !== false) {
    setTabSession(data.token, data.user || data);
  }
  return data;
}

export async function resendVerificationCode(email: string): Promise<{ status?: string; message?: string }> {
  const res = await fetch(`${API_BASE_URL}/api/auth/resend-code`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ email }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || "Failed to resend verification code");
  return data;
}

export async function forgotPassword(email: string): Promise<{ message?: string }> {
  const res = await fetch(`${API_BASE_URL}/api/auth/forgot-password`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ email }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || "Failed to send reset code");
  return data;
}

export async function resetPassword(payload: {
  email: string;
  reset_code: string;
  new_password: string;
}): Promise<{ message?: string }> {
  const res = await fetch(`${API_BASE_URL}/api/auth/reset-password`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify(payload),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || "Password reset failed");
  return data;
}

export async function loginWithSupabaseOAuth(accessToken: string): Promise<AuthUser> {
  const res = await fetch(`${API_BASE_URL}/api/auth/oauth/supabase`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ access_token: accessToken }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || "Google sign-in failed");
  setTabSession(data.token, data.user || data);
  return data;
}

export async function logout(): Promise<void> {
  const headers = withTabAuthHeaders();
  await supabase.auth.signOut({ scope: "local" }).catch(() => {});
  await fetch(`${API_BASE_URL}/api/auth/logout`, {
    method: "POST",
    headers,
    credentials: "include",
  }).catch(() => {});
  clearTabSession();
}

export async function fetchMe(): Promise<AuthUser | null> {
  if (isTabLoggedOut()) return null;
  const res = await fetch(`${API_BASE_URL}/api/auth/me`, {
    headers: withTabAuthHeaders(),
    credentials: "include",
    cache: "no-store",
  });
  if (res.status === 401) {
    clearCurrentTabOnly();
    return null;
  }
  if (!res.ok) throw new Error("Failed to load session");
  const data = await res.json();
  pinTabSessionFromMe(data);
  return data;
}

export async function fetchUserDashboard(): Promise<UserDashboardData> {
  if (isTabLoggedOut()) throw new Error("UNAUTHORIZED");
  const res = await fetch(`${API_BASE_URL}/api/user/dashboard`, {
    headers: withTabAuthHeaders(),
    credentials: "include",
    cache: "no-store",
  });
  if (res.status === 401) {
    clearCurrentTabOnly();
    throw new Error("UNAUTHORIZED");
  }
  if (!res.ok) throw new Error("Failed to load user dashboard");
  return res.json();
}

export async function endOwnBooking(bookingId: number): Promise<void> {
  const res = await fetch(`${API_BASE_URL}/api/user/bookings/${bookingId}/end`, {
    method: "POST",
    headers: withTabAuthHeaders(),
    credentials: "include",
  });
  if (!res.ok) throw new Error("Failed to end booking");
}

export async function fetchDevDbStatus(): Promise<DevDbStatus> {
  const res = await fetch(`${API_BASE_URL}/api/dev/db-status`, { headers: withTabAuthHeaders(), credentials: "include" });
  if (res.status === 401) throw new Error("UNAUTHORIZED");
  if (res.status === 403) throw new Error("FORBIDDEN");
  if (!res.ok) throw new Error("Failed to load database status");
  return res.json();
}

export async function fetchDevHealth(): Promise<DevServerHealth> {
  const res = await fetch(`${API_BASE_URL}/api/dev/health`, { headers: withTabAuthHeaders(), credentials: "include" });
  if (res.status === 401) throw new Error("UNAUTHORIZED");
  if (res.status === 403) throw new Error("FORBIDDEN");
  if (!res.ok) throw new Error("Failed to load server health");
  return res.json();
}

export async function fetchDevLogs(level?: string): Promise<DevLogsResponse> {
  const url = level
    ? `${API_BASE_URL}/api/dev/logs?level=${encodeURIComponent(level)}`
    : `${API_BASE_URL}/api/dev/logs`;
  const res = await fetch(url, { headers: withTabAuthHeaders(), credentials: "include" });
  if (res.status === 401) throw new Error("UNAUTHORIZED");
  if (res.status === 403) throw new Error("FORBIDDEN");
  if (!res.ok) throw new Error("Failed to load logs");
  return res.json();
}

export async function fetchDevUsers(): Promise<DevUsersResponse> {
  const res = await fetch(`${API_BASE_URL}/api/dev/users`, { headers: withTabAuthHeaders(), credentials: "include" });
  if (res.status === 401) throw new Error("UNAUTHORIZED");
  if (res.status === 403) throw new Error("FORBIDDEN");
  if (!res.ok) throw new Error("Failed to load users");
  return res.json();
}

export async function fetchDevLoginAttempts(statusFilter?: string): Promise<DevLoginAttemptsResponse> {
  const url = statusFilter
    ? `${API_BASE_URL}/api/dev/login-attempts?status=${encodeURIComponent(statusFilter)}&limit=100`
    : `${API_BASE_URL}/api/dev/login-attempts?limit=100`;
  const res = await fetch(url, { headers: withTabAuthHeaders(), credentials: "include" });
  if (res.status === 401) throw new Error("UNAUTHORIZED");
  if (res.status === 403) throw new Error("FORBIDDEN");
  if (!res.ok) throw new Error("Failed to load login attempts");
  return res.json();
}

export async function toggleDevUserStatus(userId: number, isActive: boolean): Promise<AuthUser> {
  const res = await fetch(`${API_BASE_URL}/api/dev/users/${userId}/status`, {
    method: "PATCH",
    headers: withTabAuthHeaders({ "Content-Type": "application/json" }),
    credentials: "include",
    body: JSON.stringify({ is_active: isActive }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || "Failed to update user status");
  return data;
}
