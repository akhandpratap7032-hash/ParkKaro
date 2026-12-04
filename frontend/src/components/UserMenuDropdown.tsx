"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { LayoutDashboard, LogOut, ShieldCheck, User as UserIcon } from "lucide-react";
import { AuthUser } from "@/types";
import { logout } from "@/lib/api";
import UserAvatar from "@/components/UserAvatar";

interface UserMenuDropdownProps {
  user: AuthUser;
  tone?: "light" | "dark";
  onLoggedOut?: () => void;
}

export default function UserMenuDropdown({
  user,
  tone = "light",
  onLoggedOut,
}: UserMenuDropdownProps) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [signingOut, setSigningOut] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const handleOutsideClick = (event: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", handleOutsideClick);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handleOutsideClick);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, []);

  const displayName = user.full_name?.trim() || (user.role === "developer" ? "Developer" : "Driver");

  const handleSignOut = async () => {
    setSigningOut(true);
    try {
      await logout();
    } finally {
      setOpen(false);
      setSigningOut(false);
      onLoggedOut?.();
      router.replace("/login");
    }
  };

  const triggerClasses =
    tone === "dark"
      ? "peer w-10 h-10 inline-flex items-center justify-center p-0 rounded-full overflow-hidden hover:ring-4 hover:ring-white/25 focus:outline-none focus:ring-4 focus:ring-[#FFCA20]/50 transition-all shrink-0 cursor-pointer"
      : "peer w-10 h-10 inline-flex items-center justify-center p-0 rounded-full overflow-hidden hover:ring-4 hover:ring-slate-200/80 focus:outline-none focus:ring-4 focus:ring-[#FFCA20]/50 transition-all shrink-0 cursor-pointer";
  const tooltipMeta = [
    user.vehicle_number?.trim() || "",
    user.phone_number?.trim() || "",
  ]
    .filter(Boolean)
    .join(" • ");

  return (
    <div ref={containerRef} className="relative group">
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`${displayName} (${user.email}) account menu`}
        className={triggerClasses}
      >
        <UserAvatar
          src={user.avatar_url}
          name={user.full_name}
          email={user.email}
          sizeClass="w-10 h-10"
          textSizeClass="text-sm"
        />
      </button>

      {!open && (
        <div
          role="tooltip"
          className="hidden group-hover:block peer-focus-visible:block absolute right-0 top-[calc(100%+8px)] rounded-lg bg-[#3C4043] text-white px-3 py-2 shadow-lg pointer-events-none whitespace-nowrap z-[1220] text-left"
        >
          <p className="text-xs font-bold leading-snug text-white">ParkKaro Account</p>
          <p className="text-xs font-medium leading-snug text-[#BDC1C6]">{displayName}</p>
          <p className="text-xs font-normal leading-snug text-[#BDC1C6]">{user.email}</p>
          {tooltipMeta && (
            <p className="text-[11px] font-normal leading-snug text-[#9AA0A6] mt-0.5">{tooltipMeta}</p>
          )}
        </div>
      )}

      {open && (
        <div
          role="menu"
          className="absolute right-0 mt-2 w-64 rounded-2xl bg-white border border-slate-200 shadow-xl py-2 z-[1210] text-slate-900"
        >
          <div className="px-4 py-3 border-b border-slate-100 flex items-center gap-3">
            <UserAvatar
              src={user.avatar_url}
              name={user.full_name}
              email={user.email}
              sizeClass="w-10 h-10"
              textSizeClass="text-sm"
            />
            <div className="min-w-0">
              <p className="text-sm font-black text-slate-900 truncate">{displayName}</p>
              <p className="text-[11px] text-slate-500 truncate">{user.email}</p>
            </div>
          </div>

          <div className="py-1">
            <Link
              href="/dashboard"
              role="menuitem"
              onClick={() => setOpen(false)}
              className="flex items-center gap-2.5 px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 hover:text-[#111827] transition-colors"
            >
              <LayoutDashboard className="w-4 h-4 text-[#1C4178]" />
              <span>Dashboard</span>
            </Link>
            <Link
              href="/profile"
              role="menuitem"
              onClick={() => setOpen(false)}
              className="flex items-center gap-2.5 px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 hover:text-[#111827] transition-colors"
            >
              <UserIcon className="w-4 h-4 text-emerald-600" />
              <span>Profile</span>
            </Link>
            {user.role === "developer" && (
              <Link
                href="/dev-dashboard"
                role="menuitem"
                onClick={() => setOpen(false)}
                className="flex items-center gap-2.5 px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 hover:text-[#111827] transition-colors"
              >
                <ShieldCheck className="w-4 h-4 text-[#1C4178]" />
                <span>Developer Console</span>
              </Link>
            )}
          </div>

          <div className="border-t border-slate-100 pt-1">
            <button
              type="button"
              role="menuitem"
              onClick={handleSignOut}
              disabled={signingOut}
              className="w-full flex items-center gap-2.5 px-4 py-2 text-xs font-bold text-rose-600 hover:bg-rose-50 transition-colors disabled:opacity-60"
            >
              <LogOut className="w-4 h-4" />
              <span>{signingOut ? "Signing out..." : "Sign Out"}</span>
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
