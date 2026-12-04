"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { CheckCircle2, Car, Mail, Phone, ShieldCheck } from "lucide-react";
import { AuthUser } from "@/types";
import { fetchMe, logout } from "@/lib/api";
import { extractAvatarUrl } from "@/lib/avatar";
import { supabase } from "@/lib/supabaseClient";
import UserAvatar from "@/components/UserAvatar";
import UserMenuDropdown from "@/components/UserMenuDropdown";

export default function ProfilePage() {
  const router = useRouter();
  const [user, setUser] = useState<AuthUser | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    const loadProfile = async () => {
      try {
        const me = await fetchMe();
        if (!active) return;
        if (!me) {
          router.replace("/login");
          return;
        }
        let avatarUrl = extractAvatarUrl(me);
        let fullName = me.full_name;
        if (!avatarUrl || !fullName) {
          const { data } = await supabase.auth.getUser().catch(() => ({ data: { user: null } }));
          if (data?.user && data.user.email?.toLowerCase() === me.email.toLowerCase()) {
            avatarUrl = avatarUrl || extractAvatarUrl(data.user);
            fullName =
              fullName ||
              (data.user.user_metadata?.full_name as string | undefined) ||
              (data.user.user_metadata?.name as string | undefined) ||
              null;
          }
        }
        if (active) {
          setUser({ ...me, full_name: fullName, avatar_url: avatarUrl });
        }
      } catch {
        if (active) router.replace("/login");
      } finally {
        if (active) setLoading(false);
      }
    };
    loadProfile();
    return () => {
      active = false;
    };
  }, [router]);

  const handleLogout = async () => {
    await logout();
    router.replace("/login");
  };

  if (loading || !user) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-50 text-xs font-bold text-slate-500">
        Loading profile...
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="max-w-5xl mx-auto px-4 h-16 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <Link href="/" className="px-3.5 py-1.5 rounded-full bg-[#FFCA20] text-[#111827] font-black text-base">
              parkkaro
            </Link>
            <span className="px-2.5 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200 text-[11px] font-black uppercase">
              Profile
            </span>
          </div>
          <div className="flex items-center gap-2 text-xs font-bold">
            <Link href="/dashboard" className="px-3 py-1.5 rounded-xl bg-slate-100 text-slate-700">
              Dashboard
            </Link>
            <Link href="/" className="px-3 py-1.5 rounded-xl bg-slate-100 text-slate-700">
              Live Map
            </Link>
            <UserMenuDropdown user={user} />
          </div>
        </div>
      </header>

      <main className="max-w-4xl mx-auto px-4 py-8 space-y-6">
        <section className="bg-white rounded-3xl border border-slate-200 p-6 sm:p-8 shadow-sm">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-5">
            <div className="flex items-center gap-4">
              <UserAvatar
                src={user.avatar_url}
                name={user.full_name}
                email={user.email}
                sizeClass="w-20 h-20"
                textSizeClass="text-2xl"
              />
              <div>
                <div className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200 text-[10px] font-black uppercase mb-1.5">
                  <CheckCircle2 className="w-3 h-3" />
                  <span>{user.is_verified ? "Verified Account" : "Active Account"}</span>
                </div>
                <h1 className="text-2xl font-black text-slate-900">
                  {user.full_name || "ParkKaro Driver"}
                </h1>
                <p className="text-sm text-slate-500 mt-0.5">{user.email}</p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <Link
                href="/dashboard"
                className="px-4 py-2.5 rounded-2xl bg-[#FFCA20] hover:bg-[#F2BC10] text-[#111827] font-black text-xs shadow-sm"
              >
                My Bookings
              </Link>
              <button
                type="button"
                onClick={handleLogout}
                className="px-4 py-2.5 rounded-2xl bg-rose-50 hover:bg-rose-100 text-rose-700 border border-rose-200 font-bold text-xs"
              >
                Sign Out
              </button>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 mt-6 pt-6 border-t border-slate-100">
            <div className="p-4 rounded-2xl bg-slate-50 border border-slate-200">
              <div className="flex items-center gap-2 text-[11px] font-bold uppercase text-slate-500">
                <Mail className="w-3.5 h-3.5 text-[#1C4178]" />
                <span>Email Address</span>
              </div>
              <p className="text-sm font-bold text-slate-900 mt-1 break-all">{user.email}</p>
            </div>

            <div className="p-4 rounded-2xl bg-slate-50 border border-slate-200">
              <div className="flex items-center gap-2 text-[11px] font-bold uppercase text-slate-500">
                <ShieldCheck className="w-3.5 h-3.5 text-[#1C4178]" />
                <span>Account Role</span>
              </div>
              <p className="text-sm font-bold text-slate-900 mt-1 capitalize">{user.role}</p>
            </div>

            <div className="p-4 rounded-2xl bg-slate-50 border border-slate-200">
              <div className="flex items-center gap-2 text-[11px] font-bold uppercase text-slate-500">
                <Phone className="w-3.5 h-3.5 text-[#1C4178]" />
                <span>Phone Number</span>
              </div>
              <p className="text-sm font-bold text-slate-900 mt-1">
                {user.phone_number || "Not added"}
                {user.phone_number && (
                  <span className="ml-2 text-[11px] font-semibold text-emerald-700">
                    ({user.is_phone_verified ? "Verified" : "Unverified"})
                  </span>
                )}
              </p>
            </div>

            <div className="p-4 rounded-2xl bg-slate-50 border border-slate-200">
              <div className="flex items-center gap-2 text-[11px] font-bold uppercase text-slate-500">
                <Car className="w-3.5 h-3.5 text-[#1C4178]" />
                <span>Registered Vehicle</span>
              </div>
              <p className="text-sm font-bold text-slate-900 mt-1">
                {user.vehicle_number || "Not registered"}
              </p>
            </div>
          </div>
        </section>
      </main>
    </div>
  );
}
