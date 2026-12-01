"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { Eye, EyeOff, Lock, Mail, MapPin, ShieldCheck, Sparkles, Ticket, Clock, User } from "lucide-react";
import { fetchMe, login, loginWithSupabaseOAuth, signup } from "@/lib/api";
import { supabase } from "@/lib/supabaseClient";

export default function LoginPage() {
  const router = useRouter();
  const [mode, setMode] = useState<"login" | "signup">("login");
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [googleLoading, setGoogleLoading] = useState(false);

  const redirectByRole = useCallback(
    (role: string) => {
      router.replace(role === "developer" ? "/dev-dashboard" : "/dashboard");
    },
    [router]
  );

  useEffect(() => {
    let active = true;
    const init = async () => {
      try {
        const params = new URLSearchParams(window.location.search);
        const hashParams = new URLSearchParams(window.location.hash.replace(/^#/, ""));
        const oauthError = params.get("error_description") || hashParams.get("error_description");
        if (oauthError && active) {
          setError(oauthError);
        }

        const {
          data: { session },
        } = await supabase.auth.getSession();

        if (session?.access_token) {
          if (active) setGoogleLoading(true);
          const user = await loginWithSupabaseOAuth(session.access_token);
          await supabase.auth.signOut({ scope: "local" }).catch(() => {});
          window.history.replaceState({}, document.title, window.location.pathname);
          if (active) redirectByRole(user.role);
          return;
        }
      } catch (err: unknown) {
        await supabase.auth.signOut({ scope: "local" }).catch(() => {});
        if (active) {
          setError(err instanceof Error ? err.message : "Google sign-in failed");
          setGoogleLoading(false);
        }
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
    };
  }, [redirectByRole]);

  const handleGoogleLogin = async () => {
    setError(null);
    setGoogleLoading(true);
    try {
      const { error: oauthErr } = await supabase.auth.signInWithOAuth({
        provider: "google",
        options: {
          redirectTo: `${window.location.origin}/login`,
        },
      });
      if (oauthErr) throw new Error(oauthErr.message);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Unable to start Google sign-in");
      setGoogleLoading(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const user =
        mode === "signup"
          ? await signup({ email: email.trim(), password, full_name: fullName.trim() || undefined })
          : await login({ email: email.trim(), password });
      redirectByRole(user.role);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      className="min-h-screen flex flex-col justify-between text-slate-900"
      style={{
        backgroundColor: "#f8fafc",
        backgroundImage:
          "radial-gradient(circle at 12% 15%, rgba(255, 202, 32, 0.16), transparent 38%), radial-gradient(circle at 88% 85%, rgba(28, 65, 120, 0.12), transparent 42%)",
      }}
    >
      <header className="sticky top-0 z-30 border-b border-slate-200/80 bg-white/90 backdrop-blur-md">
        <div className="max-w-5xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between">
          <Link
            href="/"
            className="inline-flex items-center gap-2 bg-[#FFCA20] hover:bg-[#F2BC10] text-[#111827] px-4 py-1.5 rounded-full font-black text-lg tracking-tight shadow-sm transition-all"
          >
            <span>parkkaro</span>
          </Link>
          <div className="flex items-center gap-2 text-xs font-bold">
            <Link
              href="/"
              className="px-3.5 py-2 rounded-xl bg-[#1C4178] hover:bg-[#153360] text-white font-extrabold shadow-sm transition-colors flex items-center gap-1.5"
            >
              <MapPin className="w-3.5 h-3.5 text-[#FFCA20]" />
              <span>Live Map</span>
            </Link>
          </div>
        </div>
      </header>

      <main className="flex-1 flex items-center justify-center px-4 sm:px-6 py-8 sm:py-12">
        <div className="w-full max-w-4xl grid grid-cols-1 lg:grid-cols-12 gap-6 items-stretch">
          <aside className="hidden lg:flex lg:col-span-5 flex-col justify-between rounded-[28px] bg-gradient-to-br from-[#1C4178] via-[#173664] to-[#0F2342] text-white p-8 shadow-2xl relative overflow-hidden">
            <div className="relative z-10">
              <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-[#FFCA20] text-[#111827] text-[11px] font-black uppercase tracking-wider mb-6">
                <Sparkles className="w-3.5 h-3.5" />
                <span>Smart Driver Pass</span>
              </span>
              <h2 className="text-3xl font-black leading-tight tracking-tight">
                Find, lock &amp; park without the guesswork.
              </h2>
              <p className="text-sm text-blue-100/85 mt-3 leading-relaxed">
                Reserve legal parking bays in seconds, check live rush, and keep your digital pass ready.
              </p>
            </div>

            <div className="relative z-10 space-y-3 my-8">
              <div className="flex items-start gap-3 p-3.5 rounded-2xl bg-white/10 border border-white/10">
                <Clock className="w-4 h-4 text-[#FFCA20] mt-0.5 shrink-0" />
                <div>
                  <p className="text-xs font-extrabold">Real-Time Availability</p>
                  <p className="text-[11px] text-blue-100/80">Live 2W &amp; 4W slot counts across active zones.</p>
                </div>
              </div>
              <div className="flex items-start gap-3 p-3.5 rounded-2xl bg-white/10 border border-white/10">
                <Ticket className="w-4 h-4 text-[#FFCA20] mt-0.5 shrink-0" />
                <div>
                  <p className="text-xs font-extrabold">Instant Digital Pass</p>
                  <p className="text-[11px] text-blue-100/80">One-tap check-in and active booking timer.</p>
                </div>
              </div>
              <div className="flex items-start gap-3 p-3.5 rounded-2xl bg-white/10 border border-white/10">
                <ShieldCheck className="w-4 h-4 text-[#FFCA20] mt-0.5 shrink-0" />
                <div>
                  <p className="text-xs font-extrabold">Verified Account Access</p>
                  <p className="text-[11px] text-blue-100/80">Protected sessions for your bookings and account.</p>
                </div>
              </div>
            </div>

            <div className="relative z-10 pt-4 border-t border-white/15 flex items-center justify-between text-[11px] text-blue-100/75 font-semibold">
              <span>Indore &bull; Chandigarh &bull; Goa</span>
              <span className="text-[#FFCA20] font-bold">ParkKaro</span>
            </div>
          </aside>

          <section className="lg:col-span-7 bg-white rounded-[28px] border border-slate-200/90 shadow-[0_24px_64px_rgba(15,23,42,0.09)] p-6 sm:p-9 flex flex-col justify-center">
            <div className="mb-6">
              <h1 className="text-2xl sm:text-[28px] font-black text-[#111827] tracking-tight">
                {mode === "login" ? "Welcome Back" : "Create Driver Account"}
              </h1>
              <p className="text-xs sm:text-sm text-slate-500 mt-1">
                Sign in to manage your active parking bookings and digital pass.
              </p>
            </div>

            <div className="grid grid-cols-2 gap-1 bg-slate-100 p-1.5 rounded-2xl mb-5">
              <button
                type="button"
                onClick={() => {
                  setMode("login");
                  setError(null);
                }}
                className={`py-2.5 rounded-xl text-xs font-extrabold transition-all ${
                  mode === "login" ? "bg-white text-slate-900 shadow-sm" : "text-slate-500 hover:text-slate-800"
                }`}
              >
                Sign In
              </button>
              <button
                type="button"
                onClick={() => {
                  setMode("signup");
                  setError(null);
                }}
                className={`py-2.5 rounded-xl text-xs font-extrabold transition-all ${
                  mode === "signup" ? "bg-white text-slate-900 shadow-sm" : "text-slate-500 hover:text-slate-800"
                }`}
              >
                Create Account
              </button>
            </div>

            <button
              type="button"
              onClick={handleGoogleLogin}
              disabled={googleLoading || submitting}
              className="w-full py-3 px-4 bg-white hover:bg-slate-50 border border-slate-200 rounded-xl text-sm font-bold text-[#111827] shadow-sm transition-all flex items-center justify-center gap-2.5 disabled:opacity-60"
            >
              <svg className="w-4 h-4 shrink-0" viewBox="0 0 24 24" aria-hidden="true">
                <path fill="#4285F4" d="M23.745 12.27c0-.7-.06-1.4-.19-2.07H12v4.51h6.6c-.29 1.52-1.14 2.82-2.4 3.68v3.05h3.88c2.27-2.09 3.665-5.17 3.665-9.17Z" />
                <path fill="#34A853" d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.88-3.05c-1.08.72-2.45 1.16-4.05 1.16-3.12 0-5.77-2.11-6.72-4.96H1.29v3.14C3.26 21.3 7.31 24 12 24Z" />
                <path fill="#FBBC05" d="M5.28 14.24c-.24-.72-.38-1.49-.38-2.24s.14-1.52.38-2.24V6.62H1.29C.47 8.24 0 10.06 0 12s.47 3.76 1.29 5.38l3.99-3.14Z" />
                <path fill="#EA4335" d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.31 0 3.26 2.7 1.29 6.62l3.99 3.14c.95-2.85 3.6-4.96 6.72-4.96Z" />
              </svg>
              <span>{googleLoading ? "Connecting to Google..." : "Continue with Google"}</span>
            </button>

            <div className="relative flex items-center justify-center my-4">
              <div className="border-t border-slate-200 w-full" />
              <span className="bg-white px-3 text-[11px] font-bold uppercase tracking-wider text-slate-400 shrink-0">
                or with email
              </span>
              <div className="border-t border-slate-200 w-full" />
            </div>

            {error && (
              <div className="mb-4 p-3.5 rounded-2xl bg-rose-50 border border-rose-200 text-rose-700 text-xs font-semibold">
                {error}
              </div>
            )}

            <form onSubmit={handleSubmit} className="space-y-4">
              {mode === "signup" && (
                <div>
                  <label className="block text-xs font-bold text-[#374151] mb-1.5">Full Name</label>
                  <div className="relative">
                    <User className="w-4 h-4 text-slate-400 absolute left-3.5 top-3.5" />
                    <input
                      type="text"
                      maxLength={120}
                      value={fullName}
                      onChange={(e) => setFullName(e.target.value)}
                      placeholder="Rahul Sharma"
                      className="w-full pl-10 pr-3.5 py-3 rounded-xl bg-slate-50/80 border border-slate-200 text-sm focus:bg-white focus:outline-none focus:ring-2 focus:ring-[#FFCA20] focus:border-[#1C4178]"
                    />
                  </div>
                </div>
              )}

              <div>
                <label className="block text-xs font-bold text-[#374151] mb-1.5">Email Address</label>
                <div className="relative">
                  <Mail className="w-4 h-4 text-slate-400 absolute left-3.5 top-3.5" />
                  <input
                    type="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="you@example.com"
                    className="w-full pl-10 pr-3.5 py-3 rounded-xl bg-slate-50/80 border border-slate-200 text-sm focus:bg-white focus:outline-none focus:ring-2 focus:ring-[#FFCA20] focus:border-[#1C4178]"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-bold text-[#374151] mb-1.5">Password</label>
                <div className="relative">
                  <Lock className="w-4 h-4 text-slate-400 absolute left-3.5 top-3.5" />
                  <input
                    type={showPassword ? "text" : "password"}
                    required
                    minLength={8}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Minimum 8 chars (letters + numbers)"
                    className="w-full pl-10 pr-10 py-3 rounded-xl bg-slate-50/80 border border-slate-200 text-sm focus:bg-white focus:outline-none focus:ring-2 focus:ring-[#FFCA20] focus:border-[#1C4178]"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((prev) => !prev)}
                    aria-label={showPassword ? "Hide password" : "Show password"}
                    className="absolute right-3 top-3 text-slate-400 hover:text-[#1C4178] p-0.5 transition-colors"
                  >
                    {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </button>
                </div>
              </div>

              <button
                type="submit"
                disabled={submitting || googleLoading}
                className="w-full py-3.5 rounded-xl bg-[#FFCA20] hover:bg-[#F2BC10] text-[#111827] font-black text-xs sm:text-sm uppercase tracking-wider shadow-md shadow-amber-300/30 disabled:opacity-60 transition-all"
              >
                {submitting ? "Please wait..." : mode === "signup" ? "Create Account" : "Sign In"}
              </button>
            </form>
          </section>
        </div>
      </main>

      <footer className="max-w-5xl mx-auto w-full px-4 text-center text-[11px] text-slate-400 py-4">
        &copy; 2026 ParkKaro &middot; Smart Urban Parking
      </footer>
    </div>
  );
}
