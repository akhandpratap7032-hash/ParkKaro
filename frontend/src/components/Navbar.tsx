"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { UserCircle } from "lucide-react";
import { fetchMe, getBackendOrigin } from "@/lib/api";
import { extractAvatarUrl } from "@/lib/avatar";
import { supabase } from "@/lib/supabaseClient";
import { AuthUser } from "@/types";
import UserMenuDropdown from "@/components/UserMenuDropdown";

interface NavbarProps {
  selectedCity?: string;
  onSelectCity?: (city: string) => void;
  availableCities?: string[];
  backendStatus?: "connected" | "connecting" | "error";
  totalSpots?: number;
}

export default function Navbar({ onSelectCity }: NavbarProps) {
  const [backendOrigin, setBackendOrigin] = useState("http://127.0.0.1:8000");
  const [user, setUser] = useState<AuthUser | null>(null);
  const [barStyle, setBarStyle] = useState<{ left: number; width: number }>({ left: 0, width: 0 });
  const mapLinkRef = useRef<HTMLAnchorElement>(null);

  const moveBarTo = useCallback((el: HTMLElement | null) => {
    if (!el || el.offsetWidth === 0) return;
    setBarStyle({ left: el.offsetLeft, width: el.offsetWidth });
  }, []);

  useEffect(() => {
    moveBarTo(mapLinkRef.current);
    const onResize = () => moveBarTo(mapLinkRef.current);
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, [moveBarTo]);

  useEffect(() => {
    let active = true;
    setBackendOrigin(getBackendOrigin());

    const loadAuthUser = async () => {
      try {
        const me = await fetchMe();
        if (!active) return;
        if (!me) {
          setUser(null);
          return;
        }
        let avatarUrl = extractAvatarUrl(me);
        if (!avatarUrl) {
          const { data } = await supabase.auth.getUser().catch(() => ({ data: { user: null } }));
          if (data?.user && data.user.email?.toLowerCase() === me.email.toLowerCase()) {
            avatarUrl = extractAvatarUrl(data.user);
          }
        }
        if (active) {
          setUser({ ...me, avatar_url: avatarUrl });
        }
      } catch {
        if (active) setUser(null);
      }
    };

    loadAuthUser();
    return () => {
      active = false;
    };
  }, []);

  return (
    <header className="sticky top-0 z-[1200] w-full bg-white border-b border-[#E5E7EB]">
      <div className="max-w-[1440px] mx-auto px-4 sm:px-6 h-16 flex items-center justify-between gap-4">
        <button
          type="button"
          onClick={() => onSelectCity && onSelectCity("All")}
          className="inline-flex items-center justify-center bg-[#FFCA20] hover:bg-[#F2BC10] text-[#111827] px-4 py-1.5 rounded-full font-black text-base sm:text-[17px] tracking-tight transition-colors shrink-0"
        >
          parkkaro
        </button>

        <div className="flex items-center gap-4 sm:gap-7">
          <nav
            onMouseLeave={() => moveBarTo(mapLinkRef.current)}
            className="relative flex items-center gap-4 sm:gap-6 text-[13px] sm:text-sm font-medium text-[#374151]"
            aria-label="Main navigation"
          >
            <a
              href={`${backendOrigin}/home`}
              onMouseEnter={(e) => moveBarTo(e.currentTarget)}
              onFocus={(e) => moveBarTo(e.currentTarget)}
              className="hover:text-[#111827] py-1 transition-colors whitespace-nowrap"
            >
              Home
            </a>
            <Link
              ref={mapLinkRef}
              href="/"
              onMouseEnter={(e) => moveBarTo(e.currentTarget)}
              onFocus={(e) => moveBarTo(e.currentTarget)}
              className="text-[#111827] font-bold py-1 whitespace-nowrap"
            >
              Live Map
            </Link>
            <a
              href={`${backendOrigin}/home#about`}
              onMouseEnter={(e) => moveBarTo(e.currentTarget)}
              onFocus={(e) => moveBarTo(e.currentTarget)}
              className="hidden md:inline-block hover:text-[#111827] py-1 transition-colors whitespace-nowrap"
            >
              About Us
            </a>
            <a
              href={`${backendOrigin}/home#safety`}
              onMouseEnter={(e) => moveBarTo(e.currentTarget)}
              onFocus={(e) => moveBarTo(e.currentTarget)}
              className="hidden md:inline-block hover:text-[#111827] py-1 transition-colors whitespace-nowrap"
            >
              Safety
            </a>
            <a
              href={`${backendOrigin}/home#contact`}
              onMouseEnter={(e) => moveBarTo(e.currentTarget)}
              onFocus={(e) => moveBarTo(e.currentTarget)}
              className="hidden md:inline-block hover:text-[#111827] py-1 transition-colors whitespace-nowrap"
            >
              Contact Us
            </a>
            <span
              aria-hidden="true"
              className="pointer-events-none absolute bottom-0 h-[2px] bg-[#FFCA20] rounded-full transition-all duration-200 ease-out"
              style={{ left: barStyle.left, width: barStyle.width }}
            />
          </nav>

          {user ? (
            <UserMenuDropdown user={user} onLoggedOut={() => setUser(null)} />
          ) : (
            <Link
              href="/login"
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full bg-emerald-50/70 hover:bg-emerald-100/80 border border-emerald-500/70 text-emerald-800 text-xs sm:text-sm font-semibold transition-colors shrink-0"
            >
              <UserCircle className="w-4 h-4 text-emerald-700" />
              <span className="truncate max-w-[110px]">Sign In</span>
            </Link>
          )}
        </div>
      </div>
    </header>
  );
}
