"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { Eye, EyeOff, Lock, Mail, Phone, User } from "lucide-react";
import {
  fetchMe,
  forgotPassword,
  getBackendOrigin,
  login,
  loginWithSupabaseOAuth,
  resendVerificationCode,
  resetPassword,
  signUpUser,
  verifyUserAccount,
} from "@/lib/api";
import { supabase } from "@/lib/supabaseClient";

type AuthMode = "login" | "signup" | "verify" | "forgot";

export default function LoginPage() {
  const router = useRouter();
  const [mode, setMode] = useState<AuthMode>("login");
  const [backendOrigin, setBackendOrigin] = useState("http://127.0.0.1:8000");

  const [fullName, setFullName] = useState("");
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);

  const [verifyEmail, setVerifyEmail] = useState("");
  const [verifyCode, setVerifyCode] = useState("");

  const [forgotEmail, setForgotEmail] = useState("");
  const [resetStage, setResetStage] = useState(false);
  const [resetCode, setResetCode] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");

  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [googleLoading, setGoogleLoading] = useState(false);
  const oauthProcessingRef = useRef(false);

  const redirectByRole = useCallback(
    (role: string) => {
      void role;
      const rawNext =
        typeof window !== "undefined"
          ? new URLSearchParams(window.location.search).get("next") || ""
          : "";
      const safeNext = rawNext.startsWith("/") && !rawNext.startsWith("//") ? rawNext : "/";
      router.replace(safeNext);
    },
    [router]
  );

  useEffect(() => {
    setBackendOrigin(getBackendOrigin());
    let active = true;

    const completeOAuthSession = async (accessToken: string) => {
      if (oauthProcessingRef.current) return;
      oauthProcessingRef.current = true;
      try {
        if (active) setGoogleLoading(true);
        const user = await loginWithSupabaseOAuth(accessToken);
        await supabase.auth.signOut({ scope: "local" }).catch(() => {});
        Object.keys(localStorage).forEach((k) => {
          if (k.startsWith("sb-") && k.endsWith("-auth-token")) localStorage.removeItem(k);
        });
        const rawNext = new URLSearchParams(window.location.search).get("next") || "";
        const safeNext = rawNext.startsWith("/") && !rawNext.startsWith("//") ? rawNext : "";
        window.history.replaceState(
          {},
          document.title,
          window.location.pathname + (safeNext ? `?next=${encodeURIComponent(safeNext)}` : "")
        );
        redirectByRole(user.role);
      } catch (err: unknown) {
        oauthProcessingRef.current = false;
        await supabase.auth.signOut({ scope: "local" }).catch(() => {});
        if (active) {
          setError(err instanceof Error ? err.message : "Google sign-in failed");
          setGoogleLoading(false);
        }
      }
    };

    const { data: authListener } = supabase.auth.onAuthStateChange((event, session) => {
      if ((event === "SIGNED_IN" || event === "INITIAL_SESSION") && session?.access_token) {
        completeOAuthSession(session.access_token);
      }
    });

    const init = async () => {
      const params = new URLSearchParams(window.location.search);
      const hashParams = new URLSearchParams(window.location.hash.replace(/^#/, ""));
      const oauthError = params.get("error_description") || hashParams.get("error_description");
      if (oauthError && active) {
        setError(oauthError);
      }

      const hasCallback =
        params.has("code") ||
        hashParams.has("access_token") ||
        window.location.hash.includes("access_token=");

      let accessToken = hashParams.get("access_token") || "";
      const authCode = params.get("code") || "";

      try {
        if (!accessToken && authCode) {
          if (active) setGoogleLoading(true);
          const { data: exchData, error: exchErr } = await supabase.auth.exchangeCodeForSession(authCode);
          if (exchErr) throw new Error(exchErr.message || "Google sign-in failed");
          accessToken = exchData.session?.access_token || "";
        }

        if (!accessToken) {
          const {
            data: { session },
          } = await supabase.auth.getSession();
          accessToken = session?.access_token || "";
        }

        if (accessToken) {
          await completeOAuthSession(accessToken);
          return;
        }
      } catch (err: unknown) {
        if (active) {
          setError(err instanceof Error ? err.message : "Google sign-in failed");
          setGoogleLoading(false);
        }
        return;
      }

      if (hasCallback) {
        if (active) setGoogleLoading(true);
        return;
      }

      fetchMe()
        .then((me) => {
          if (me && active) redirectByRole(me.role);
        })
        .catch(() => {});
    };

    init();
    return () => {
      active = false;
      authListener.subscription.unsubscribe();
    };
  }, [redirectByRole]);

  const switchMode = (nextMode: AuthMode) => {
    setMode(nextMode);
    setError(null);
    setNotice(null);
    if (nextMode === "forgot") {
      setResetStage(false);
      if (identifier.includes("@")) {
        setForgotEmail(identifier.trim());
      }
    }
  };

  const handleGoogleLogin = async () => {
    setError(null);
    setNotice(null);
    setGoogleLoading(true);
    try {
      const rawNext = new URLSearchParams(window.location.search).get("next") || "";
      const safeNext = rawNext.startsWith("/") && !rawNext.startsWith("//") ? rawNext : "";
      const nextSuffix = safeNext ? `?next=${encodeURIComponent(safeNext)}` : "";
      const { error: oauthErr } = await supabase.auth.signInWithOAuth({
        provider: "google",
        options: {
          redirectTo: `${window.location.origin}/login${nextSuffix}`,
          scopes: "openid email profile",
          queryParams: {
            prompt: "select_account",
          },
        },
      });
      if (oauthErr) throw new Error(oauthErr.message);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Unable to start Google sign-in");
      setGoogleLoading(false);
    }
  };

function normalizeLoginIdentifier(raw: string): string {
  const trimmed = raw.trim();
  if (!trimmed || trimmed.includes("@") || /[a-zA-Z]/.test(trimmed.replace(/^tel:\s*/i, ""))) {
    return trimmed;
  }
  const compact = trimmed
    .replace(/^tel:\s*/i, "")
    .replace(/[\s().\-/]+/g, "")
    .replace(/^00/, "+");
  if (/^[6-9]\d{9}$/.test(compact)) return `+91${compact}`;
  if (compact.startsWith("+91")) {
    const nat = compact.slice(3).replace(/^0+/, "");
    if (/^[6-9]\d{9}$/.test(nat)) return `+91${nat}`;
  }
  if (compact.startsWith("0")) {
    const stripped = compact.replace(/^0+/, "");
    if (/^[6-9]\d{9}$/.test(stripped)) return `+91${stripped}`;
  }
  if (compact.startsWith("91")) {
    const nat = compact.slice(2).replace(/^0+/, "");
    if (/^[6-9]\d{9}$/.test(nat)) return `+91${nat}`;
  }
  return trimmed;
}

  const handleSignInOrSignUp = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    setSubmitting(true);
    try {
      if (mode === "signup") {
        const cleanEmail = identifier.trim();
        const res = await signUpUser({
          full_name: fullName.trim() || "Driver",
          email: cleanEmail,
          password,
        });
        if (!res.is_verified && res.role !== "developer") {
          setVerifyEmail(res.user?.email || cleanEmail);
          setVerifyCode("");
          setMode("verify");
          setNotice(res.message || `Enter the 6-digit verification code sent to ${cleanEmail}.`);
          return;
        }
        redirectByRole(res.user?.role || res.role || "user");
        return;
      }

      const cleanIdentifier = normalizeLoginIdentifier(identifier);
      if (cleanIdentifier !== identifier) setIdentifier(cleanIdentifier);
      const user = await login({ email_or_phone: cleanIdentifier, password });
      if (user.is_verified === false && user.role !== "developer") {
        const targetEmail = user.email || identifier.trim();
        setVerifyEmail(targetEmail);
        setVerifyCode("");
        setMode("verify");
        setNotice("Please verify your email with the 6-digit code sent to your inbox.");
        return;
      }
      redirectByRole(user.role);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setSubmitting(false);
    }
  };

  const handleVerifySubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    setSubmitting(true);
    try {
      const res = await verifyUserAccount(verifyEmail.trim(), verifyCode.trim());
      const role = res.user?.role || res.role || "user";
      redirectByRole(role);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Verification failed");
    } finally {
      setSubmitting(false);
    }
  };

  const handleResendVerify = async () => {
    if (!verifyEmail.trim()) {
      setError("Enter your registered email address first.");
      return;
    }
    setError(null);
    setNotice(null);
    setSubmitting(true);
    try {
      const res = await resendVerificationCode(verifyEmail.trim());
      if (res.status === "already_verified") {
        setMode("login");
        setNotice(res.message || "Your account is already verified. Sign in below.");
        return;
      }
      setNotice(res.message || `A new verification code was sent to ${verifyEmail.trim()}.`);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Could not resend verification code");
    } finally {
      setSubmitting(false);
    }
  };

  const handleForgotSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    setSubmitting(true);
    try {
      if (!resetStage) {
        const res = await forgotPassword(forgotEmail.trim());
        setResetStage(true);
        setNotice(res.message || `Enter the 6-digit reset code sent to ${forgotEmail.trim()}.`);
        return;
      }
      if (newPassword !== confirmPassword) {
        throw new Error("Passwords do not match.");
      }
      const res = await resetPassword({
        email: forgotEmail.trim(),
        reset_code: resetCode.trim(),
        new_password: newPassword,
      });
      setIdentifier(forgotEmail.trim());
      setPassword("");
      setResetCode("");
      setNewPassword("");
      setConfirmPassword("");
      setMode("login");
      setNotice(res.message || "Password updated! Sign in with your new password.");
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Password recovery failed");
    } finally {
      setSubmitting(false);
    }
  };

  const headingText =
    mode === "signup"
      ? "Create ParkKaro Account"
      : mode === "verify"
      ? "Verify Your Email"
      : mode === "forgot"
      ? "Reset Password"
      : "Sign In to ParkKaro";

  return (
    <div className="min-h-screen flex flex-col justify-between bg-white text-[#111827] antialiased">
      {/* Minimalist White Header */}
      <header className="w-full bg-white">
        <div className="max-w-6xl mx-auto px-5 sm:px-8 h-20 flex items-center justify-between gap-4">
          <Link
            href="/"
            className="inline-flex items-center justify-center bg-[#FFCA20] hover:bg-[#F2BC10] text-[#111827] px-4 py-1.5 rounded-full font-black text-base sm:text-[17px] tracking-tight transition-colors shrink-0"
          >
            parkkaro
          </Link>

          <nav className="flex items-center gap-4 sm:gap-7 text-[13px] sm:text-sm font-medium text-[#374151]" aria-label="Main navigation">
            <Link href="/" className="hover:text-[#111827] transition-colors whitespace-nowrap">
              Home
            </Link>
            <Link
              href="/login"
              className="text-[#111827] font-semibold underline underline-offset-8 decoration-2 decoration-[#111827] whitespace-nowrap"
            >
              Sign In / Sign Up
            </Link>
            <a
              href={`${backendOrigin}/home#about`}
              className="hidden sm:inline-block hover:text-[#111827] transition-colors whitespace-nowrap"
            >
              About Us
            </a>
            <a
              href={`${backendOrigin}/home#safety`}
              className="hidden sm:inline-block hover:text-[#111827] transition-colors whitespace-nowrap"
            >
              Safety
            </a>
            <a
              href={`${backendOrigin}/home#contact`}
              className="hidden sm:inline-block hover:text-[#111827] transition-colors whitespace-nowrap"
            >
              Contact Us
            </a>
          </nav>
        </div>
      </header>

      {/* Main Centered Auth Section */}
      <main className="flex-1 flex flex-col items-center justify-center px-4 sm:px-6 pt-2 pb-12">
        <div className="text-center mb-6">
          <span className="inline-block bg-[#1F2128] text-[#FFCA20] font-extrabold text-xs sm:text-[13px] tracking-tight px-4 py-1 rounded-full">
            parkkaro
          </span>
          <h1 className="text-[26px] sm:text-[32px] font-black text-[#111827] tracking-tight mt-3 leading-tight">
            {headingText}
          </h1>
        </div>

        <section className="w-full max-w-[430px] bg-[#FAF9F5] rounded-2xl border border-[#E5E7EB] shadow-[0_12px_36px_rgba(15,23,42,0.06)] overflow-hidden">
          {/* Underline Tabs */}
          <div className="grid grid-cols-2 border-b border-[#E5E7EB] bg-[#FAF9F5]">
            <button
              type="button"
              onClick={() => switchMode("login")}
              className={`py-3.5 text-sm border-b-2 -mb-px transition-colors text-center ${
                mode === "login"
                  ? "font-bold text-[#111827] border-[#111827]"
                  : "font-medium text-[#6B7280] hover:text-[#111827] border-transparent"
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => switchMode("signup")}
              className={`py-3.5 text-sm border-b-2 -mb-px transition-colors text-center ${
                mode === "signup"
                  ? "font-bold text-[#111827] border-[#111827]"
                  : "font-medium text-[#6B7280] hover:text-[#111827] border-transparent"
              }`}
            >
              Sign Up
            </button>
          </div>

          {(mode === "verify" || mode === "forgot") && (
            <div className="px-6 pt-3.5 pb-1 flex items-center justify-between text-xs border-b border-[#E5E7EB]/70 bg-white/40">
              <button
                type="button"
                onClick={() => switchMode("verify")}
                className={`py-1 ${mode === "verify" ? "font-extrabold text-[#111827] underline" : "font-bold text-[#1C4178] hover:underline"}`}
              >
                Verify Email Code
              </button>
              <button
                type="button"
                onClick={() => switchMode("login")}
                className="font-semibold text-[#6B7280] hover:text-[#111827] py-1"
              >
                Back to Sign In
              </button>
            </div>
          )}

          <div className="p-6 sm:p-7">
            {error && (
              <div className="mb-4 p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-xs font-semibold">
                {error}
              </div>
            )}

            {notice && (
              <div className="mb-4 p-3 rounded-xl bg-blue-50 border border-blue-200 text-blue-800 text-xs font-semibold">
                {notice}
              </div>
            )}

            {(mode === "login" || mode === "signup") && (
              <>
                <form onSubmit={handleSignInOrSignUp} className="space-y-4">
                  {mode === "signup" && (
                    <div>
                      <label className="block text-xs font-semibold text-[#1E2025] mb-1.5">Full Name</label>
                      <div className="relative">
                        <User className="w-4 h-4 text-slate-500 absolute left-3.5 top-3" />
                        <input
                          type="text"
                          maxLength={120}
                          required
                          value={fullName}
                          onChange={(e) => setFullName(e.target.value)}
                          placeholder="Rahul Sharma"
                          className="w-full pl-10 pr-3.5 py-2.5 rounded-xl bg-[#ECEEF0] border border-[#E2E5E9] text-sm font-medium text-[#111827] placeholder:text-slate-400 focus:bg-white focus:border-[#111827] focus:outline-none focus:ring-2 focus:ring-[#FFCA20]/60"
                        />
                      </div>
                    </div>
                  )}

                  <div>
                    <label className="block text-xs font-semibold text-[#1E2025] mb-1.5">
                      {mode === "signup" ? "Email Address" : "Email or Number"}
                    </label>
                    <div className="relative">
                      {mode === "signup" ? (
                        <Mail className="w-4 h-4 text-slate-500 absolute left-3.5 top-3" />
                      ) : (
                        <Phone className="w-4 h-4 text-slate-500 absolute left-3.5 top-3" />
                      )}
                      <input
                        type={mode === "signup" ? "email" : "text"}
                        required
                        value={identifier}
                        onChange={(e) => setIdentifier(e.target.value)}
                        onBlur={() => {
                          if (mode !== "signup") {
                            const norm = normalizeLoginIdentifier(identifier);
                            if (norm !== identifier) setIdentifier(norm);
                          }
                        }}
                        placeholder={mode === "signup" ? "name@example.com" : "name@example.com or +91 9876543210"}
                        className="w-full pl-10 pr-3.5 py-2.5 rounded-xl bg-[#ECEEF0] border border-[#E2E5E9] text-sm font-medium text-[#111827] placeholder:text-slate-400 focus:bg-white focus:border-[#111827] focus:outline-none focus:ring-2 focus:ring-[#FFCA20]/60"
                      />
                    </div>
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-[#1E2025] mb-1.5">Password</label>
                    <div className="relative">
                      <Lock className="w-4 h-4 text-slate-500 absolute left-3.5 top-3" />
                      <input
                        type={showPassword ? "text" : "password"}
                        required
                        minLength={8}
                        value={password}
                        onChange={(e) => setPassword(e.target.value)}
                        placeholder={mode === "signup" ? "8+ chars (letters + numbers)" : "Enter your password"}
                        className="w-full pl-10 pr-10 py-2.5 rounded-xl bg-[#ECEEF0] border border-[#E2E5E9] text-sm font-medium text-[#111827] placeholder:text-slate-400 focus:bg-white focus:border-[#111827] focus:outline-none focus:ring-2 focus:ring-[#FFCA20]/60"
                      />
                      <button
                        type="button"
                        onClick={() => setShowPassword((prev) => !prev)}
                        aria-label={showPassword ? "Hide password" : "Show password"}
                        className="absolute right-3 top-2.5 text-slate-500 hover:text-[#111827] p-0.5 transition-colors"
                      >
                        {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                      </button>
                    </div>

                    {mode === "login" && (
                      <div className="text-right mt-1.5">
                        <button
                          type="button"
                          onClick={() => switchMode("forgot")}
                          className="text-xs font-semibold text-[#2563EB] hover:text-[#1D4ED8] underline underline-offset-2"
                        >
                          Forgot password?
                        </button>
                      </div>
                    )}
                  </div>

                  <button
                    type="submit"
                    disabled={submitting || googleLoading}
                    className="w-full py-3 px-4 rounded-full bg-[#FFCA20] hover:bg-[#F2BC10] active:scale-[0.99] text-[#111827] font-extrabold text-xs sm:text-[13px] uppercase tracking-wider shadow-sm disabled:opacity-60 transition-all"
                  >
                    {submitting ? "PLEASE WAIT..." : mode === "signup" ? "CREATE ACCOUNT" : "SIGN IN"}
                  </button>
                </form>

                {/* OR Divider + Google Pill Button */}
                <div className="mt-4">
                  <div className="relative flex items-center justify-center mb-4">
                    <div className="border-t border-[#E5E7EB] w-full" />
                    <span className="bg-[#FAF9F5] px-3 text-[11px] font-semibold uppercase tracking-wider text-slate-400 shrink-0">
                      OR
                    </span>
                    <div className="border-t border-[#E5E7EB] w-full" />
                  </div>

                  <button
                    type="button"
                    onClick={handleGoogleLogin}
                    disabled={googleLoading || submitting}
                    className="w-full py-2.5 px-4 bg-white hover:bg-slate-50 active:scale-[0.99] border border-[#E2E5E9] rounded-full text-xs sm:text-[13px] font-extrabold text-[#111827] uppercase tracking-wide shadow-sm transition-all flex items-center justify-center gap-2.5 disabled:opacity-60"
                  >
                    <svg className="w-4 h-4 shrink-0" viewBox="0 0 24 24" aria-hidden="true">
                      <path fill="#4285F4" d="M23.745 12.27c0-.7-.06-1.4-.19-2.07H12v4.51h6.6c-.29 1.52-1.14 2.82-2.4 3.68v3.05h3.88c2.27-2.09 3.665-5.17 3.665-9.17Z" />
                      <path fill="#34A853" d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.88-3.05c-1.08.72-2.45 1.16-4.05 1.16-3.12 0-5.77-2.11-6.72-4.96H1.29v3.14C3.26 21.3 7.31 24 12 24Z" />
                      <path fill="#FBBC05" d="M5.28 14.24c-.24-.72-.38-1.49-.38-2.24s.14-1.52.38-2.24V6.62H1.29C.47 8.24 0 10.06 0 12s.47 3.76 1.29 5.38l3.99-3.14Z" />
                      <path fill="#EA4335" d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.31 0 3.26 2.7 1.29 6.62l3.99 3.14c.95-2.85 3.6-4.96 6.72-4.96Z" />
                    </svg>
                    <span>{googleLoading ? "CONNECTING TO GOOGLE..." : "CONTINUE WITH GOOGLE"}</span>
                  </button>
                </div>

                {mode === "login" ? (
                  <p className="text-center text-xs text-[#4B5563] mt-5">
                    New to ParkKaro?{" "}
                    <button
                      type="button"
                      onClick={() => switchMode("signup")}
                      className="font-semibold text-[#2563EB] hover:text-[#1D4ED8] underline underline-offset-2"
                    >
                      Create an account
                    </button>
                  </p>
                ) : (
                  <div className="text-center text-xs text-[#4B5563] mt-5 space-y-1.5">
                    <p>
                      Already have an account?{" "}
                      <button
                        type="button"
                        onClick={() => switchMode("login")}
                        className="font-semibold text-[#2563EB] hover:text-[#1D4ED8] underline underline-offset-2"
                      >
                        Sign in
                      </button>
                    </p>
                    <p>
                      <button
                        type="button"
                        onClick={() => switchMode("verify")}
                        className="text-[11px] font-medium text-[#6B7280] hover:text-[#111827] underline underline-offset-2"
                      >
                        Have a 6-digit verification code?
                      </button>
                    </p>
                  </div>
                )}
              </>
            )}

            {mode === "verify" && (
              <form onSubmit={handleVerifySubmit} className="space-y-4">
                <div>
                  <label className="block text-xs font-semibold text-[#1E2025] mb-1.5">Registered Email</label>
                  <div className="relative">
                    <Mail className="w-4 h-4 text-slate-500 absolute left-3.5 top-3" />
                    <input
                      type="email"
                      required
                      value={verifyEmail}
                      onChange={(e) => setVerifyEmail(e.target.value)}
                      placeholder="name@example.com"
                      className="w-full pl-10 pr-3.5 py-2.5 rounded-xl bg-[#ECEEF0] border border-[#E2E5E9] text-sm font-medium text-[#111827] focus:bg-white focus:border-[#111827] focus:outline-none focus:ring-2 focus:ring-[#FFCA20]/60"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-[#1E2025] mb-1.5">6-Digit Verification Code</label>
                  <input
                    type="text"
                    required
                    minLength={6}
                    maxLength={6}
                    pattern="[0-9]{6}"
                    inputMode="numeric"
                    value={verifyCode}
                    onChange={(e) => setVerifyCode(e.target.value)}
                    placeholder="000000"
                    className="w-full px-4 py-3 rounded-xl bg-[#ECEEF0] border border-[#E2E5E9] text-center font-mono text-2xl tracking-[0.35em] font-black text-[#111827] focus:bg-white focus:border-[#111827] focus:outline-none focus:ring-2 focus:ring-[#FFCA20]/60"
                  />
                </div>

                <button
                  type="submit"
                  disabled={submitting}
                  className="w-full py-3 px-4 rounded-full bg-[#FFCA20] hover:bg-[#F2BC10] text-[#111827] font-extrabold text-xs sm:text-[13px] uppercase tracking-wider shadow-sm disabled:opacity-60 transition-all"
                >
                  {submitting ? "VERIFYING..." : "VERIFY & ACTIVATE ACCOUNT"}
                </button>

                <button
                  type="button"
                  onClick={handleResendVerify}
                  disabled={submitting}
                  className="w-full py-2.5 px-4 bg-white hover:bg-slate-50 border border-[#E2E5E9] text-[#111827] font-bold text-xs rounded-full transition-all"
                >
                  Resend Verification Code
                </button>
              </form>
            )}

            {mode === "forgot" && (
              <form onSubmit={handleForgotSubmit} className="space-y-4">
                <div>
                  <label className="block text-xs font-semibold text-[#1E2025] mb-1.5">Registered Email</label>
                  <div className="relative">
                    <Mail className="w-4 h-4 text-slate-500 absolute left-3.5 top-3" />
                    <input
                      type="email"
                      required
                      value={forgotEmail}
                      onChange={(e) => setForgotEmail(e.target.value)}
                      placeholder="name@example.com"
                      className="w-full pl-10 pr-3.5 py-2.5 rounded-xl bg-[#ECEEF0] border border-[#E2E5E9] text-sm font-medium text-[#111827] focus:bg-white focus:border-[#111827] focus:outline-none focus:ring-2 focus:ring-[#FFCA20]/60"
                    />
                  </div>
                </div>

                {resetStage && (
                  <>
                    <div>
                      <label className="block text-xs font-semibold text-[#1E2025] mb-1.5">6-Digit Reset Code</label>
                      <input
                        type="text"
                        required
                        minLength={6}
                        maxLength={6}
                        pattern="[0-9]{6}"
                        inputMode="numeric"
                        value={resetCode}
                        onChange={(e) => setResetCode(e.target.value)}
                        placeholder="000000"
                        className="w-full px-4 py-2.5 rounded-xl bg-[#ECEEF0] border border-[#E2E5E9] text-center font-mono text-xl tracking-[0.35em] font-black text-[#111827] focus:bg-white focus:border-[#111827] focus:outline-none focus:ring-2 focus:ring-[#FFCA20]/60"
                      />
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                      <div>
                        <label className="block text-xs font-semibold text-[#1E2025] mb-1.5">New Password</label>
                        <input
                          type="password"
                          required
                          minLength={8}
                          value={newPassword}
                          onChange={(e) => setNewPassword(e.target.value)}
                          placeholder="8+ chars"
                          className="w-full px-3.5 py-2.5 rounded-xl bg-[#ECEEF0] border border-[#E2E5E9] text-sm font-medium text-[#111827] focus:bg-white focus:border-[#111827] focus:outline-none focus:ring-2 focus:ring-[#FFCA20]/60"
                        />
                      </div>
                      <div>
                        <label className="block text-xs font-semibold text-[#1E2025] mb-1.5">Confirm Password</label>
                        <input
                          type="password"
                          required
                          minLength={8}
                          value={confirmPassword}
                          onChange={(e) => setConfirmPassword(e.target.value)}
                          placeholder="Re-enter"
                          className="w-full px-3.5 py-2.5 rounded-xl bg-[#ECEEF0] border border-[#E2E5E9] text-sm font-medium text-[#111827] focus:bg-white focus:border-[#111827] focus:outline-none focus:ring-2 focus:ring-[#FFCA20]/60"
                        />
                      </div>
                    </div>
                  </>
                )}

                <button
                  type="submit"
                  disabled={submitting}
                  className="w-full py-3 px-4 rounded-full bg-[#FFCA20] hover:bg-[#F2BC10] text-[#111827] font-extrabold text-xs sm:text-[13px] uppercase tracking-wider shadow-sm disabled:opacity-60 transition-all"
                >
                  {submitting ? "PLEASE WAIT..." : resetStage ? "UPDATE PASSWORD" : "SEND RESET CODE"}
                </button>

                <div className="flex items-center justify-between text-xs font-semibold pt-1">
                  <button
                    type="button"
                    onClick={() => setResetStage((prev) => !prev)}
                    className="text-[#2563EB] hover:underline"
                  >
                    {resetStage ? "Re-enter email" : "Already have a reset code?"}
                  </button>
                  <button
                    type="button"
                    onClick={() => switchMode("login")}
                    className="text-[#6B7280] hover:text-[#111827]"
                  >
                    Back to Sign In
                  </button>
                </div>
              </form>
            )}
          </div>
        </section>
      </main>

      <footer className="w-full px-4 text-center text-[11px] text-slate-400 py-4">
        &copy; 2026 ParkKaro &middot; Smart Urban Parking
      </footer>
    </div>
  );
}
